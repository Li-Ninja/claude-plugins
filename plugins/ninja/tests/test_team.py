#!/usr/bin/env python3
"""Verify the team.py CLI and Stop hook in a temporary state directory."""

from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time
import unittest


ROOT = Path(__file__).resolve().parent.parent
TEAM_PY = ROOT / "scripts" / "team.py"
SID = "session-1"
TEAM = "integration"


class TeamTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.teams_root = self.root / "teams"
        self.team_dir = self.teams_root / TEAM
        self.env = {
            **os.environ,
            "HOME": str(self.root),
            "CLAUDE_CODE_SESSION_ID": SID,
            "CLAUDE_TEAM_DIR": str(self.teams_root),
            "CLAUDE_TEAM_NO_NOTIFY": "1",
            "CLAUDE_PROJECTS_DIR": str(self.root / "projects"),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
        }
        self.git("init", "-q")

    def git(self, *args):
        subprocess.run(
            ["git", "-c", "user.name=Team Test", "-c", "user.email=team@example.test", *args],
            cwd=self.repo, env=self.env, check=True, capture_output=True,
        )

    def cli(self, *args, payload=None, code=0, env=None):
        result = subprocess.run(
            [sys.executable, str(TEAM_PY), *args], cwd=self.repo, env=self.env if env is None else env,
            input=json.dumps(payload) if payload is not None else "",
            text=True, capture_output=True, timeout=5,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        if code == 0:
            self.assertEqual(result.stderr, "")
        return result

    def start(self, *args, until="stop", team=TEAM):
        return self.cli("start", "--team", team, "--goal", "完成目標", "--until", until,
                        "--repo", str(self.repo), *args)

    def hook_stop(self, sid=SID, env=None):
        return self.cli("hook-stop", payload={"session_id": sid, "stop_hook_active": False}, env=env).stdout

    def state(self, team=TEAM):
        return json.loads((self.teams_root / team / "state.json").read_text(encoding="utf-8"))

    def no_sid_env(self):
        return {k: v for k, v in self.env.items() if k != "CLAUDE_CODE_SESSION_ID"}

    def team_check(self, *, code=0):
        return self.cli("team-check", "--team", TEAM, code=code, env=self.no_sid_env()).stdout.strip()

    def assert_blocked(self):
        result = json.loads(self.hook_stop())
        self.assertEqual(result, {
            "decision": "block",
            "reason": f"Next team round ({TEAM}, round {self.state()['rounds']}): "
            f"read ~/teams/{TEAM}/TEAM.md and follow /team continuous mode.",
        })

    def assert_ended(self, reason, label):
        message = json.loads(self.hook_stop())["systemMessage"]
        self.assertEqual(message, f"/team 持續模式結束：{label}。~/teams/{TEAM}/TEAM.md")
        self.assert_team_ended(reason)
        self.assertEqual(self.hook_stop(), "")

    def assert_team_ended(self, reason, team=TEAM):
        self.assertTrue((self.teams_root / team / "STOP").is_file())
        state = self.state(team)
        self.assertEqual(state["status"], "ended")
        self.assertEqual(state["end_reason"], reason)

    # ---- deadlines ----

    def test_wall_clock_deadline(self):
        parse_deadline = runpy.run_path(str(TEAM_PY))["parse_deadline"]
        now = datetime(2026, 12, 4, 14, 0)
        self.assertEqual(parse_deadline("13:30", now), datetime(2026, 12, 5, 13, 30))
        self.assertEqual(parse_deadline("14:05", now), datetime(2026, 12, 4, 14, 5))
        self.assertEqual(parse_deadline("2026-12-08 08:20", now), datetime(2026, 12, 8, 8, 20))

    def test_duration_and_open_deadlines(self):
        for spec, minutes in (("90m", 90), ("1h30m", 90), ("3h", 180)):
            with self.subTest(spec=spec):
                before = datetime.now().astimezone()
                self.start("--force", until=spec)
                deadline = datetime.fromisoformat(self.state()["deadline"])
                self.assertGreaterEqual(deadline, before + timedelta(minutes=minutes, seconds=-1))
                self.assertLessEqual(deadline, datetime.now().astimezone() + timedelta(minutes=minutes))
        for spec in ("stop", "none"):
            self.start("--force", until=spec)
            self.assertIsNone(self.state()["deadline"])

    def test_invalid_input(self):
        for spec in ("tomorrow", "25:00", "", "h"):
            with self.subTest(spec=spec):
                self.cli("start", "--team", TEAM, "--goal", "g", "--until", spec, code=2)
        self.cli("start", "--team", TEAM, "--goal", "g", "--until", "stop", code=2, env=self.no_sid_env())
        for slug in ("", ".", "..", ".sessions", "nested/team", "a" * 81):
            with self.subTest(slug=slug):
                self.assertIn("--team", self.cli(
                    "start", "--team", slug, "--goal", "g", "--until", "stop", code=2).stderr)
                self.assertIn("--team", self.cli("team-check", "--team", slug, code=2).stderr)
        self.assertFalse(self.teams_root.exists())

    # ---- start / stop ----

    def test_start_writes_state_and_session_marker(self):
        self.team_dir.mkdir(parents=True)
        (self.team_dir / "STOP").touch()
        output = self.start(until="90m").stdout
        state = self.state()
        self.assertEqual((state["slug"], state["brain_sid"], state["status"]), (TEAM, SID, "active"))
        self.assertEqual(state["repo"], str(self.repo))
        self.assertEqual(state["lines"], {})
        self.assertFalse((self.team_dir / "STOP").exists())
        self.assertEqual((self.teams_root / ".sessions" / SID).read_text(encoding="utf-8"), TEAM + "\n")
        self.assertIn(str(self.team_dir), output)

    def test_slug_reuse_requires_force(self):
        self.start()
        self.cli("stop")
        result = self.cli("start", "--team", TEAM, "--goal", "g", "--until", "stop", code=2)
        self.assertIn("--force", result.stderr)
        self.assert_team_ended("user-stop")
        self.start("--force")
        self.assertEqual(self.state()["status"], "active")
        self.assertFalse((self.team_dir / "STOP").exists())

    def test_second_team_in_same_session(self):
        self.start()
        self.cli("start", "--team", "other", "--goal", "g", "--until", "stop", code=2)
        self.start("--force", team="other")
        self.assert_team_ended("user-stop")
        self.assertEqual(self.state("other")["status"], "active")
        self.assertEqual((self.teams_root / ".sessions" / SID).read_text(encoding="utf-8"), "other\n")

    def test_stop_and_done(self):
        self.cli("stop")  # nothing active: silent no-op
        self.start()
        self.assertIn("使用者停止", self.cli("stop").stdout)
        self.assert_team_ended("user-stop")
        self.assertFalse((self.teams_root / ".sessions" / SID).exists())
        self.start("--force")
        self.cli("stop", "--done")
        self.assert_team_ended("done")
        self.start("--force")
        self.cli("stop", "--team", TEAM, env=self.no_sid_env())
        self.assert_team_ended("user-stop")

    # ---- until ----

    def test_until_extends_from_now_and_keeps_lines(self):
        self.start(until="30m")
        self.cli("line", "worker", "running")
        before = self.state()
        start = datetime.now().astimezone()
        output = self.cli("until", "1h30m").stdout
        after = self.state()
        deadline = datetime.fromisoformat(after["deadline"])
        self.assertGreaterEqual(deadline, start + timedelta(minutes=90, seconds=-1))
        self.assertLessEqual(deadline, datetime.now().astimezone() + timedelta(minutes=90))
        self.assertIn("截止：", output)
        self.assertIn("剩餘", output)
        self.assertEqual({k: v for k, v in after.items() if k != "deadline"},
                         {k: v for k, v in before.items() if k != "deadline"})

    def test_until_clears_deadline(self):
        for spec in ("stop", "none"):
            with self.subTest(spec=spec):
                self.start("--force", until="3h")
                self.assertEqual(self.cli("until", spec).stdout.strip(), "截止：直到使用者停止")
                self.assertIsNone(self.state()["deadline"])
                self.assertEqual(self.team_check(), "ok, remaining 直到使用者停止")

    def test_until_rejects_invalid_and_past_wall_clock(self):
        self.start(until="3h")
        before = self.state()
        for spec in ("tomorrow", "25:00", "", "2000-01-01 00:00"):
            with self.subTest(spec=spec):
                self.assertIn("無效的 until", self.cli("until", spec, code=2).stderr)
        self.assertEqual(self.state(), before)

    def test_until_requires_active_team(self):
        self.assertIn("沒有進行中的團隊", self.cli("until", "3h", code=2).stderr)
        self.start()
        self.cli("stop")
        self.assertIn("沒有進行中的團隊", self.cli("until", "3h", code=2).stderr)
        self.assertIn("CLAUDE_CODE_SESSION_ID", self.cli("until", "3h", code=2, env=self.no_sid_env()).stderr)
        self.start("--force")
        self.cli("until", "--sid", SID, "90m", env=self.no_sid_env())
        self.assertIsNotNone(self.state()["deadline"])

    def test_until_cannot_touch_team_taken_over_by_another_session(self):
        self.start(until="3h")
        self.cli("start", "--sid", "another", "--team", TEAM, "--goal", "g", "--until", "stop",
                 "--repo", str(self.repo), "--force")
        self.assertIn("不是團隊的大腦", self.cli("until", "90m", code=2).stderr)
        self.assertIsNone(self.state()["deadline"])

    def test_until_shortened_to_now_ends_at_next_stop_and_team_check(self):
        self.start(until="3h")
        self.cli("line", "worker", "running")
        self.cli("until", "0m")
        self.assertEqual(self.team_check(code=3), "已到截止時間")
        self.assert_ended("deadline", "已到截止時間")

    # ---- lines / status ----

    def test_line_update_and_status(self):
        self.start()
        name = "a" * 40
        for status in ("running", "waiting-user", "done", "cancelled"):
            with self.subTest(status=status):
                self.assertEqual(self.cli("line", name, status).stdout, "")
                row = self.state()["lines"][name]
                self.assertEqual(row["state"], status)
                self.assertIsNotNone(datetime.fromisoformat(row["updated_at"]).utcoffset())
        status = self.cli("status").stdout
        self.assertIn(TEAM, status)
        self.assertIn(f"{name}\tcancelled\t{self.state()['lines'][name]['updated_at']}", status)
        summary = json.loads(self.cli("status", "--json").stdout)
        self.assertEqual(summary["lines"], self.state()["lines"])
        self.assertIsNone(summary["remaining_seconds"])
        other = json.loads(self.cli("status", "--team", TEAM, "--json", env=self.no_sid_env()).stdout)
        self.assertEqual(other["slug"], TEAM)

    def test_line_validation_and_active_team_requirement(self):
        result = self.cli("line", "worker", "running", code=2)
        self.assertIn("此 session 沒有進行中的團隊", result.stderr)
        self.start()
        for name in ("", "UPPERCASE", "has_underscore", "nested/line", "a" * 41):
            with self.subTest(name=name):
                self.cli("line", name, "running", code=2)
        self.cli("line", "worker", "unknown", code=2)
        self.assertEqual(self.state()["lines"], {})
        self.cli("stop")
        self.cli("line", "worker", "done", code=2)
        self.cli("ask", code=2)

    # ---- team-check ----

    def test_team_check(self):
        self.assertEqual(self.team_check(code=3), "找不到團隊")
        self.start(until="90m")
        self.assertTrue(self.team_check().startswith("ok, remaining "))
        (self.team_dir / "STOP").touch()
        self.assertEqual(self.team_check(code=3), "使用者停止")
        self.start("--force", until="2000-01-01 00:00")
        self.assertEqual(self.team_check(code=3), "已到截止時間")
        self.start("--force")
        self.assertEqual(self.team_check(), "ok, remaining 直到使用者停止")
        self.cli("stop", "--done")
        self.assertEqual(self.team_check(code=3), "團隊已結束")
        (self.team_dir / "state.json").write_text("{", encoding="utf-8")
        self.assertEqual(self.team_check(code=3), "團隊紀錄無法讀取")

    # ---- Stop hook ----

    def test_hook_is_silent_without_team(self):
        self.assertEqual(self.hook_stop(), "")
        self.assertEqual(self.cli("hook-stop", payload={}).stdout, "")
        self.assertEqual(self.cli("hook-stop", payload={"session_id": "../x"}).stdout, "")
        self.assertEqual(self.cli("hook-stop").stdout, "")  # empty stdin
        self.assertFalse(self.teams_root.exists())

    def test_hook_ignores_other_sessions(self):
        self.start()
        self.assertEqual(self.hook_stop(sid="someone-else"), "")
        self.assertEqual(self.state()["rounds"], 0)

    def test_block_rounds_and_idle_end(self):
        self.start("--idle-limit", "2")
        self.assert_blocked()
        self.assertEqual(self.state()["rounds"], 1)
        self.assert_blocked()
        self.assertEqual(self.state()["idle"], 1)
        self.assert_ended("idle", "連續多回合沒有進展")

    def test_commit_progress_resets_idle(self):
        self.start("--idle-limit", "2")
        self.assert_blocked()
        self.assert_blocked()
        self.assertEqual(self.state()["idle"], 1)
        (self.repo / "file.txt").write_text("x", encoding="utf-8")
        self.git("add", "file.txt")
        self.git("commit", "-qm", "x")
        self.assert_blocked()
        self.assertEqual(self.state()["idle"], 0)

    def test_active_lines_yield_and_reset_idle(self):
        for status in ("running", "waiting-user"):
            with self.subTest(status=status):
                self.start("--force", "--idle-limit", "2")
                self.assert_blocked()
                self.assert_blocked()
                before = self.state()
                self.assertEqual(before["idle"], 1)
                self.cli("line", "worker", status)
                self.assertEqual(self.hook_stop(), "")
                after = self.state()
                self.assertEqual(after["rounds"], before["rounds"])
                self.assertEqual(after["idle"], 0)
                self.assertIsNone(after["fingerprint"])
                self.cli("line", "worker", "done")
                self.assert_blocked()

    def subagent(self, agent, finished):
        directory = self.root / "projects" / "some-project" / SID / "subagents"
        directory.mkdir(parents=True, exist_ok=True)
        meta = directory / f"agent-{agent}.meta.json"
        if finished is None:
            meta.write_text("{", encoding="utf-8")
        else:
            meta.write_text(json.dumps({"finished": finished}), encoding="utf-8")

    def test_line_jobs_attach_and_status_shows_subagents(self):
        self.start()
        self.cli("line", "build", "running", "--job", "a1", "--job", "a2", "--job", "a1")
        self.assertEqual(self.state()["lines"]["build"]["jobs"], ["a1", "a2"])
        self.cli("line", "build", "--add-job", "a3")
        line = self.state()["lines"]["build"]
        self.assertEqual((line["state"], line["jobs"]), ("running", ["a1", "a2", "a3"]))
        self.cli("line", "other", "--add-job", "a4", code=2)
        self.cli("line", "build", "--add-job", "a4", "--job", "a5", code=2)
        self.cli("line", "build", "running", "--add-job", "a4", code=2)
        self.cli("line", "build", "--job", "bad/id", code=2)
        self.subagent("a1", True)
        self.subagent("a2", False)
        status = self.cli("status").stdout
        self.assertIn("a1: completed, a2: running, a3: missing", status)

    def test_hook_rests_until_every_attached_subagent_finished(self):
        self.start("--idle-limit", "5")
        self.cli("line", "build", "running", "--job", "a1", "--job", "a2")
        self.cli("line", "docs", "running", "--job", "b1")
        self.subagent("a1", True)
        self.subagent("a2", False)
        self.subagent("b1", True)
        self.assertEqual(self.hook_stop(), "")
        self.subagent("a2", None)  # unreadable meta counts as still working
        self.assertEqual(self.hook_stop(), "")
        self.subagent("a2", True)
        result = json.loads(self.hook_stop())
        self.assertEqual(result["decision"], "block")
        self.assertIn("subagents finished on lines build, docs.", result["reason"])
        self.assertIn(f"~/teams/{TEAM}/TEAM.md", result["reason"])
        self.cli("line", "docs", "waiting-user")
        self.assertEqual(self.hook_stop(), "")
        self.cli("line", "docs", "done")
        self.cli("line", "build", "--add-job", "a3")
        self.assertEqual(self.hook_stop(), "")  # a3 has no transcript yet: still starting

    def test_finished_lines_do_not_yield(self):
        self.start("--idle-limit", "1")
        self.cli("line", "finished", "done")
        self.cli("line", "abandoned", "cancelled")
        self.assert_blocked()
        self.assert_ended("idle", "連續多回合沒有進展")

    def test_deadline_ends_before_active_lines_and_ask(self):
        self.start(until="2000-01-01 00:00")
        self.cli("line", "working", "running")
        self.cli("ask")
        self.assert_ended("deadline", "已到截止時間")
        self.assertEqual(self.state()["rounds"], 0)

    def test_ask_once(self):
        self.start()
        self.cli("ask")
        self.assertEqual(self.hook_stop(), "")
        self.assertFalse(self.state()["ask_once"])
        self.assert_blocked()

    def test_stop_file_takes_precedence(self):
        self.start()
        self.cli("line", "worker", "running")
        self.cli("ask")
        (self.team_dir / "STOP").touch()
        self.assert_ended("user-stop", "使用者停止")
        self.assertFalse((self.teams_root / ".sessions" / SID).exists())

    def test_max_rounds(self):
        self.start("--max-rounds", "1")
        self.assert_blocked()
        self.cli("line", "worker", "running")
        self.assert_ended("max-rounds", "已達回合上限")
        self.assertEqual(self.state()["rounds"], 1)

    def test_hook_exceptions_fail_open(self):
        self.start()
        (self.team_dir / "state.json").write_text("{", encoding="utf-8")
        self.assertEqual(self.hook_stop(), "")
        self.assertIn("JSONDecodeError", (self.teams_root / "hook-error.log").read_text(encoding="utf-8"))

    @unittest.skipIf(os.name == "nt", "POSIX shell shim")
    def test_slow_git_does_not_delay_hook(self):
        self.start()
        binary_dir = self.root / "bin"
        binary_dir.mkdir()
        git = binary_dir / "git"
        git.write_text("#!/bin/sh\nexec /bin/sleep 10\n", encoding="utf-8")
        git.chmod(0o755)
        env = {**self.env, "PATH": f"{binary_dir}{os.pathsep}{self.env['PATH']}"}
        before = time.monotonic()
        result = json.loads(self.hook_stop(env=env))
        self.assertLess(time.monotonic() - before, 3)
        self.assertEqual(result["decision"], "block")


class ManifestTest(unittest.TestCase):
    def test_hook_points_at_script(self):
        hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        command = hooks["hooks"]["Stop"][0]["hooks"][0]["command"]
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/scripts/team.py", command)
        self.assertTrue(command.endswith("hook-stop"))

    def test_versions_agree(self):
        plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        market = json.loads((ROOT.parent.parent / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        entry = next(p for p in market["plugins"] if p["name"] == plugin["name"])
        self.assertEqual(entry["version"], plugin["version"])


if __name__ == "__main__":
    unittest.main()
