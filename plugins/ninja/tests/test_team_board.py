"""Exercise the team board CLI with isolated team files and subagent transcripts."""

import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest


TESTS = Path(__file__).resolve().parent
TOOL = TESTS.parent / "scripts" / "team-board.py"
FIXTURES = TESTS / "testdata" / "team-board"
TEAM = "fixture-team"
SID = "70fe5e76-9bae-4431-924f-243114a6a905"


class TeamBoardTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.fixture = self.root / "board-fixture"
        shutil.copytree(FIXTURES, self.fixture)
        self.teams = self.fixture / "teams"
        self.directory = self.teams / TEAM
        self.subagents = self.fixture / "projects" / "fixture-project" / SID / "subagents"
        self.env = {
            **os.environ,
            "HOME": str(self.root),
            "CLAUDE_TEAM_DIR": str(self.teams),
            "CLAUDE_PROJECTS_DIR": str(self.fixture / "projects"),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
        }
        old = time.time() - 30 * 60
        os.utime(self.subagents / "agent-child.jsonl", (old, old))

    def command(self, *args, team=TEAM, git=False):
        cmd = [sys.executable, str(TOOL), "--team", team, *args]
        return cmd if git else cmd + ["--no-git"]

    def cli(self, *args, team=TEAM, code=0, git=False):
        result = subprocess.run(
            self.command(*args, team=team, git=git), env=self.env, text=True, capture_output=True, timeout=10,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return result

    def board(self, team=TEAM):
        return (self.teams / team / "board.html").read_text(encoding="utf-8")

    def row(self, html, first):
        match = re.search(rf"<tr><td>(?:<code>)?{re.escape(first)}(?:</code>)?</td>.*?</tr>", html)
        self.assertIsNotNone(match, first)
        return match[0]

    def test_board_content_filters_escaping_and_order(self):
        self.assertEqual(self.cli().stderr, "")
        html = self.board()
        head = [
            "整合看板測試", "整合中", TEAM, "generated-at", "active", "2026-12-09T15:00:00+08:00",
            "&lt;script&gt;alert(&quot;board&quot;)&lt;/script&gt;",
        ]
        body = [
            "使用者待決項目", "採用現有 API", "API 測試", "a1b2c3d", "驗證 A|B", "交接完成等複查",
            "37.2M", "1,002", "17,000,005", "31,995,015", "output_tokens</dt><dd>103",
            "大腦本身</dt><dd>37.2M", "各線 subagent</dt><dd>28<",
        ]
        for value in head + body:
            self.assertIn(value, html)
        for omitted in (
            "<script>", "已回答的項目", "已關閉的項目", "第二行狀態應忽略", "fixture.invalid",
            "ignored-column", "忽略程式碼範例", "這段應忽略", "實驗機",
        ):
            self.assertNotIn(omitted, html)
        self.assertIn('<meta http-equiv="refresh" content="30">', html)
        self.assertIn('<section class="urgent"><h2>⚠ 等你決定</h2>', html)
        sections = (
            "⚠ 等你決定", "各線", "交辦 U", "Subagent", "本輪換算用量（大腦＋各線 subagent）",
            "最近 10 筆整合分支 commit",
        )
        ordered = [html.index(f"<h2>{heading}</h2>") for heading in sections]
        self.assertEqual(ordered, sorted(ordered))
        self.assertEqual(re.findall(r"<td>(U[1-4])</td>", html), ["U2", "U4", "U1", "U3"])

    def test_subagent_status_from_meta_and_transcript_mtime_drives_stale(self):
        self.cli()
        html = self.board()
        child = self.row(html, "child")
        self.assertIn('<span class="pill run">running</span>', child)
        self.assertIn('class="stale">STALE', child)
        done = self.row(html, "done")
        self.assertIn('<span class="pill done">completed</span>', done)
        self.assertNotIn("STALE", done)
        gone = self.row(html, "gone")
        self.assertIn("找不到 transcript", gone)
        self.assertIn("completed", gone)
        self.assertNotIn("ledger-old", html)

        self.cli("--stale-min", "60")
        self.assertNotIn('class="stale">STALE', self.board())
        (self.subagents / "agent-child.meta.json").write_text("{", encoding="utf-8")
        self.cli()
        child = self.row(self.board(), "child")
        self.assertIn("ledger-old", child)
        self.assertNotIn('class="stale">STALE', child)

    def test_malformed_sections_leave_other_sections_visible(self):
        result = self.cli(team="malformed")
        html = self.board("malformed")
        self.assertIn("<h2>格式問題</h2>", html)
        for problem in ("工作線：表頭缺少欄位 下一步", "交辦表：缺少章節"):
            self.assertIn(problem, result.stderr)
            self.assertIn(problem, html)
        self.assertIn("仍保留的問題", html)
        self.assertIn("37.2M", html)
        self.assertIn("持續模式</dt><dd>未啟用", html)

    def test_without_state_and_start_usage_covers_whole_session(self):
        (self.directory / "state.json").unlink()
        self.assertEqual(self.cli().stderr, "")
        html = self.board()
        self.assertIn("持續模式</dt><dd>未啟用", html)
        self.assertIn("起算</dt><dd>整個 session", html)
        self.assertIn("37.2M", html)

    def test_bad_state_and_absent_transcript_have_reasons(self):
        state_path = self.directory / "state.json"
        record = json.loads(state_path.read_text(encoding="utf-8"))
        shutil.rmtree(self.fixture / "projects")
        self.cli()
        self.assertIn("無法量測：找不到 session", self.board())
        state_path.write_text("{", encoding="utf-8")
        result = self.cli()
        self.assertIn("格式問題：state.json", result.stderr)
        self.assertIn("使用者待決項目", self.board())
        state_path.write_text(json.dumps({**record, "created_at": "yesterday"}), encoding="utf-8")
        self.assertIn("缺少有效的 created_at", self.cli().stderr)

    def test_missing_plan_still_writes_error_board(self):
        result = self.cli(team="missing", code=2)
        self.assertIn("TEAM.md", result.stderr)
        self.assertIn("<h2>格式問題</h2>", self.board("missing"))
        self.assertIn("TEAM.md", self.board("missing"))

    def test_state_sid_wins_over_plan_and_mismatch_is_reported(self):
        plan = self.directory / "TEAM.md"
        plan.write_text(plan.read_text(encoding="utf-8").replace(SID, "old-brain"), encoding="utf-8")
        result = self.cli()
        self.assertIn("大腦 sid 與 state.json 不符", result.stderr)
        self.assertIn("37.2M", self.board())

    def test_git_renders_integration_history_and_fills_empty_commits(self):
        repo = self.root / "git repo"
        repo.mkdir()
        command = ["git", "-C", str(repo), "-c", "user.name=Board Test", "-c", "user.email=board@example.test"]

        def git(*args):
            return subprocess.check_output(command + list(args), env=self.env, text=True, timeout=5).strip()

        git("init", "-q")
        git("symbolic-ref", "HEAD", "refs/heads/integration")
        git("commit", "-qm", "integration <first>", "--allow-empty")
        git("branch", "work/cli")
        commit = git("rev-parse", "--short", "work/cli")
        git("commit", "-qm", "integration second", "--allow-empty")
        plan = self.directory / "TEAM.md"
        plan.write_text(plan.read_text(encoding="utf-8").replace("/fixture/repo", str(repo)), encoding="utf-8")

        self.cli()
        self.assertNotIn("integration second", self.board())
        self.assertNotIn(commit, self.row(self.board(), "cli"))
        self.cli(git=True)
        html = self.board()
        self.assertIn("integration second", html)
        self.assertIn("integration &lt;first&gt;", html)
        self.assertIn(commit, self.row(html, "cli"))
        self.assertIn("a1b2c3d", self.row(html, "build"))

    def test_watch_replaces_custom_output_and_exits_on_interrupt(self):
        output = self.root / "custom" / "board.html"
        plan = self.directory / "TEAM.md"
        original = plan.read_text(encoding="utf-8")
        with subprocess.Popen(
            self.command("--out", str(output), "--watch", "0.05"), env=self.env,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        ) as process:
            try:
                deadline = time.monotonic() + 5
                for expected in ("整合中", "等待複查"):
                    while time.monotonic() < deadline and process.poll() is None:
                        if output.exists() and expected in output.read_text(encoding="utf-8"):
                            break
                        time.sleep(0.02)
                    else:
                        self.fail(f"watch did not write {expected!r}")
                    plan.write_text(original.replace("整合中", "等待複查"), encoding="utf-8")
                process.send_signal(signal.SIGINT)
                _, stderr = process.communicate(timeout=5)
                self.assertEqual(process.returncode, 0, stderr)
            finally:
                if process.poll() is None:
                    process.kill()
        self.assertFalse((self.directory / "board.html").exists())
        self.assertEqual(list(output.parent.glob(".board-*")), [])


if __name__ == "__main__":
    unittest.main()
