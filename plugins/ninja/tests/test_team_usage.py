"""Verify usage accounting with local Claude Code transcript fixtures."""

import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest


TESTS = Path(__file__).resolve().parent
TOOL = TESTS.parent / "scripts" / "team-usage.py"
FIXTURES = TESTS / "testdata" / "team-board"
SID = "70fe5e76-9bae-4431-924f-243114a6a905"
SINCE = "2026-12-09T12:00:00+08:00"
MODULE = runpy.run_path(str(TOOL))
measure = MODULE["measure"]
subagent = MODULE["subagent"]


class TeamUsageTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.projects = self.root / "projects"
        shutil.copytree(FIXTURES / "projects", self.projects)
        self.env = {**os.environ, "HOME": str(self.root), "CLAUDE_PROJECTS_DIR": str(self.projects)}

    def cli(self, *args, sid=SID, code=0):
        result = subprocess.run(
            [sys.executable, str(TOOL), "--sid", sid, *args], env=self.env,
            text=True, capture_output=True, timeout=5,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return result

    def test_weighting_and_dedupe_across_main_and_subagent(self):
        self.assertEqual(measure(SID, since=SINCE, projects_dir=self.projects), {
            "input_tokens": 1002,
            "cache_creation_input_tokens": 17000005,
            "cache_read_input_tokens": 31995015,
            "output_tokens": 103,
            "weighted": 37201028.5,
            "weighted_human": "37.2M",
            "messages": 2,
            "malformed_lines": 1,
        })

    def test_cli_without_subagents_and_with_utc_cutoff(self):
        usage = json.loads(self.cli("--no-subagents", "--since", "2026-12-09T04:00:00Z", "--json").stdout)
        self.assertEqual((usage["input_tokens"], usage["output_tokens"], usage["messages"]), (1000, 100, 1))
        self.assertEqual(usage["weighted"], 37201000.5)
        text = self.cli().stdout
        self.assertIn("input_tokens\t1,039", text)
        self.assertIn("weighted\t37,201,065.5 (37.2M)", text)
        self.assertIn("messages\t3", text)
        self.assertIn("malformed lines skipped\t1", text)

    def test_missing_transcript(self):
        result = self.cli("--json", sid="missing", code=1)
        self.assertIn("missing", result.stderr)
        self.assertEqual(result.stdout, "")
        with self.assertRaises(FileNotFoundError):
            measure("missing", projects_dir=self.projects)

    def test_invalid_lines_do_not_discard_later_valid_entries(self):
        transcript = self.projects / "fixture-project" / "small.jsonl"
        transcript.write_bytes(
            b"\xff\n"
            b"[]\n"
            b'{"type":"assistant","timestamp":"bad","message":{"id":"wrong-time","usage":{"output_tokens":1}}}\n'
            b'{"type":"assistant","timestamp":"2026-12-09T04:00:01Z","message":{"id":"bad-usage","usage":{"output_tokens":true}}}\n'
            b'{"type":"assistant","timestamp":"2026-12-09T04:00:01Z","message":{"id":"ok","usage":{"cache_read_input_tokens":3}}}\n'
        )
        usage = measure("small", since=SINCE, projects_dir=self.projects)
        self.assertEqual((usage["malformed_lines"], usage["messages"], usage["weighted"]), (4, 1, 0.3))

    def test_only_a_subagent_transcript_and_literal_session_id(self):
        sid = "literal[1]"
        subagents = self.projects / "fixture-project" / sid / "subagents"
        subagents.mkdir(parents=True)
        (subagents / "agent-one.jsonl").write_text(
            '{"type":"assistant","message":{"id":"only","usage":{"input_tokens":5}}}\n', encoding="utf-8",
        )
        usage = measure(sid, projects_dir=self.projects)
        self.assertEqual((usage["messages"], usage["weighted"]), (1, 5))
        with self.assertRaises(FileNotFoundError):
            measure(sid, projects_dir=self.projects, subagents=False)

    def test_subagent_status_from_meta_and_transcript_mtime(self):
        self.assertEqual(subagent(SID, "child", projects_dir=self.projects)["status"], "running")
        self.assertEqual(subagent(SID, "agent-child", projects_dir=self.projects)["status"], "running")
        self.assertIsNotNone(subagent(SID, "child", projects_dir=self.projects)["last_activity"])
        self.assertEqual(
            subagent(SID, "done", projects_dir=self.projects), {"status": "completed", "last_activity": None},
        )
        meta = self.projects / "fixture-project" / SID / "subagents" / "agent-child.meta.json"
        meta.write_text("{", encoding="utf-8")
        self.assertEqual(subagent(SID, "child", projects_dir=self.projects)["status"], "unknown")
        for missing in ("gone", "../child", "", None):
            self.assertIsNone(subagent(SID, missing, projects_dir=self.projects))
        self.assertIsNone(subagent("missing", "child", projects_dir=self.projects))


if __name__ == "__main__":
    unittest.main()
