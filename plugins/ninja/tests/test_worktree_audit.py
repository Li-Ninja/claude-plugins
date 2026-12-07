#!/usr/bin/env python3
"""Exercise worktree auditing and cleanup against local temporary repositories."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest


AUDIT = Path(__file__).resolve().parent.parent / "scripts" / "worktree-audit.py"


class WorktreeAuditTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="claude-audit-test-", dir="/tmp")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.scratchpad = self.root / "s" / "test-session" / "scratchpad"
        self.scratchpad.mkdir(parents=True)
        self.teams = self.root / "teams"
        self.env = {
            **os.environ,
            "HOME": str(self.root),
            "WORKTREE_AUDIT_NO_LSOF": "1",
            "CLAUDE_TEAM_DIR": str(self.teams),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
        }
        self.git("init", "-q", "-b", "main")
        (self.repo / ".gitignore").write_text("/output/\n/.claude/\n", encoding="utf-8")
        (self.repo / "tracked").write_text("first\n", encoding="utf-8")
        self.git("add", ".gitignore", "tracked")
        self.git("commit", "-qm", "initial")

    def git(self, *args, cwd=None):
        result = subprocess.run(
            ["git", "-c", "user.name=Audit Test", "-c", "user.email=audit@example.test", *args],
            cwd=cwd or self.repo, env=self.env, check=True, capture_output=True, text=True,
        )
        return result.stdout

    def cli(self, action, *args, code=0):
        result = subprocess.run(
            [AUDIT, action, "--repo", self.repo, *args], cwd=self.repo, env=self.env,
            capture_output=True, text=True, timeout=20,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        if code == 0:
            self.assertEqual(result.stderr, "")
        return result

    def add_worktree(self, name="wt-example", *, branch=None, path=None):
        path = path or self.scratchpad / name
        options = ("-b", branch) if branch else ("--detach",)
        self.git("worktree", "add", "-q", *options, path)
        return path

    def ignored_file(self, worktree, name, data, *, offset=120):
        target = worktree / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        if offset is not None:
            metadata = Path(self.git("rev-parse", "--absolute-git-dir", cwd=worktree).strip()).stat()
            stamp = getattr(metadata, "st_birthtime", metadata.st_mtime) + offset
            os.utime(target, (stamp, stamp))
        return target

    def audit(self, *args):
        return json.loads(self.cli("audit", "--json", *args).stdout)

    def row(self, worktree, *args):
        return next(row for row in self.audit(*args)["worktrees"] if row["path"] == str(worktree))

    def test_merged_main_is_deletable(self):
        row = self.row(self.add_worktree("wt-with spaces"))
        self.assertEqual(row["verdict"], "可刪")
        self.assertEqual(row["reachability"], "merged-main")
        self.assertEqual(row["contains_branches"], ["main"])
        self.assertIsNone(row["branch"])

    def test_unmerged_detached_is_kept(self):
        worktree = self.add_worktree()
        self.git("commit", "--allow-empty", "-qm", "detached only", cwd=worktree)
        row = self.row(worktree)
        self.assertEqual(row["reachability"], "unreachable")
        self.assertEqual(row["verdict"], "保留")

    def test_feature_branch_only_is_deletable(self):
        worktree = self.add_worktree(branch="feature/demo")
        self.git("commit", "--allow-empty", "-qm", "feature only", cwd=worktree)
        row = self.row(worktree)
        self.assertEqual(row["verdict"], "可刪")
        self.assertEqual(row["reachability"], "on-branch")
        self.assertEqual(row["contains_branches"], ["feature/demo"])
        self.assertIn("移除 worktree 不刪分支 feature/demo；需要時重建", row["notes"])

    def test_remote_main_without_symbolic_alias(self):
        worktree = self.add_worktree()
        self.git("commit", "--allow-empty", "-qm", "published", cwd=worktree)
        self.git("update-ref", "refs/remotes/origin/main", self.git("rev-parse", "HEAD", cwd=worktree).strip())
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        row = self.row(worktree)
        self.assertEqual(row["reachability"], "merged-main")
        self.assertEqual(row["contains_branches"], ["origin/main"])

    def test_dirty_tracked_file_is_kept(self):
        worktree = self.add_worktree()
        (worktree / "tracked").write_text("edited\n", encoding="utf-8")
        row = self.row(worktree)
        self.assertTrue(row["tracked_dirty"])
        self.assertEqual(row["verdict"], "保留")

    def test_untracked_files_are_kept_and_list_is_capped(self):
        worktree = self.add_worktree()
        for index in range(21):
            (worktree / f"new {index:02}").touch()
        row = self.row(worktree)
        self.assertEqual(row["verdict"], "保留")
        self.assertEqual(row["untracked_count"], 21)
        self.assertEqual(row["untracked"], [f"new {index:02}" for index in range(20)])

    def test_estimate_counts_new_files_and_recommends_copy_back(self):
        worktree = self.add_worktree()
        self.ignored_file(worktree, "output/nested/new", b"new data")
        self.ignored_file(worktree, "output/changed", b"changes")
        self.ignored_file(self.repo, "output/changed", b"old", offset=None)
        source = self.ignored_file(self.repo, "output/old", b"already there", offset=None)
        old = time.time() - 300
        os.utime(source, (old, old))
        shutil.copy2(source, worktree / "output/old")
        row = self.row(worktree)
        self.assertEqual(row["verdict"], "可刪")
        self.assertEqual(row["reclaimable_bytes"], 15)
        self.assertEqual(row["copy_back"], [{"path": "output/nested/new", "size_bytes": 8}])
        self.assertEqual(row["differs"], [{"path": "output/changed", "size_bytes": 7, "main_size_bytes": 3}])

    def test_grace_period_copy_back_does_not_inflate_estimate(self):
        worktree = self.add_worktree()
        self.ignored_file(worktree, "output/early", b"early", offset=54)
        row = self.row(worktree)
        self.assertEqual(row["reclaimable_bytes"], 0)
        self.assertEqual(row["copy_back"], [{"path": "output/early", "size_bytes": 5}])

    def test_config_limits_ignored_scan_and_does_not_follow_symlinks(self):
        worktree = self.add_worktree()
        self.ignored_file(worktree, "output/include/yes", b"yes")
        self.ignored_file(worktree, "output/include/exclude/skip", b"skip")
        self.ignored_file(worktree, "output/outside", b"outside")
        (worktree / "output/include/link").symlink_to(worktree / "output", target_is_directory=True)
        config = self.repo / ".claude/worktree-audit.json"
        config.parent.mkdir()
        config.write_text(json.dumps({
            "scan_roots": ["output/include"],
            "exclude_globs": ["output/include/exclude"],
        }), encoding="utf-8")
        row = self.row(worktree)
        self.assertEqual(row["reclaimable_bytes"], 3)
        self.assertEqual(row["copy_back"], [{"path": "output/include/yes", "size_bytes": 3}])
        explicit = self.root / "explicit.json"
        explicit.write_text("{}", encoding="utf-8")
        self.assertEqual(self.row(worktree, "--config", explicit)["reclaimable_bytes"], 14)

    def test_process_cwd_blocks_removal(self):
        worktree = self.add_worktree()
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        lsof = bin_dir / "lsof"
        output = f"p123\nn{worktree}/subdir\np124\nn{worktree}-unrelated\n"
        lsof.write_text(f"#!/usr/bin/env python3\nimport sys\nsys.stdout.write({output!r})\n", encoding="utf-8")
        lsof.chmod(0o755)
        self.env["PATH"] = f"{bin_dir}{os.pathsep}{self.env['PATH']}"
        del self.env["WORKTREE_AUDIT_NO_LSOF"]
        row = self.row(worktree)
        self.assertEqual(row["verdict"], "保留")
        self.assertEqual(row["processes"], ["123"])

    def test_team_owner_prefers_matching_line(self):
        worktree = self.add_worktree()
        notes = self.teams / "sample-team"
        notes.mkdir(parents=True)
        (notes / "TEAM.md").write_text("Summary for test-session", encoding="utf-8")
        (notes / "worker.md").write_text(f"Assigned {worktree}", encoding="utf-8")
        self.assertEqual(self.row(worktree, "--team", "sample-team")["owner"], "worker")

    def test_session_other_and_prunable_worktrees(self):
        session = self.add_worktree(path=self.repo / ".claude/worktrees/session")
        self.add_worktree(path=self.root / "unrelated")
        missing = self.add_worktree("wt-prunable")
        shutil.rmtree(missing)
        result = self.audit("--min-free-gib", "1000000")
        self.assertEqual(result["other_count"], 2)
        self.assertEqual(result["prunable_count"], 1)
        self.assertTrue(any("剩餘" in warning for warning in result["warnings"]))
        row = next(row for row in result["worktrees"] if row["path"] == str(session))
        self.assertEqual(row["verdict"], "保留")
        self.assertEqual(row["reasons"], ["session worktree, app-managed"])
        text = self.cli("audit").stdout
        self.assertIn("保留  session", text)
        self.assertIn("可 prune  scratch", text)

    def test_cleanup_dry_run_does_not_copy_remove_or_prune(self):
        worktree = self.add_worktree()
        original = self.ignored_file(worktree, "output/new", b"copy me")
        missing = self.add_worktree("wt-prunable")
        shutil.rmtree(missing)
        before = self.git("worktree", "list", "--porcelain")
        result = self.cli("cleanup")
        self.assertIn("Dry run", result.stdout)
        self.assertIn(str(worktree), result.stdout)
        self.assertTrue(original.is_file())
        self.assertFalse((self.repo / "output/new").exists())
        self.assertEqual(self.git("worktree", "list", "--porcelain"), before)

    def test_cleanup_copies_missing_file_removes_worktree_and_preserves_branch(self):
        worktree = self.add_worktree(branch="feature/keep")
        self.git("commit", "--allow-empty", "-qm", "feature", cwd=worktree)
        self.ignored_file(worktree, "output/new", b"copy me")
        self.ignored_file(worktree, "output/existing", b"do not overwrite")
        original = self.ignored_file(self.repo, "output/existing", b"existing", offset=None)
        missing = self.add_worktree("wt-prunable")
        shutil.rmtree(missing)
        self.cli("cleanup", "--confirm", worktree)
        self.assertEqual((self.repo / "output/new").read_bytes(), b"copy me")
        self.assertEqual(original.read_bytes(), b"existing")
        self.assertFalse(worktree.exists())
        worktrees = self.git("worktree", "list")
        self.assertNotIn(str(worktree), worktrees)
        self.assertNotIn(str(missing), worktrees)
        self.assertEqual(self.git("branch", "--list", "feature/keep").strip(), "feature/keep")

    def test_cleanup_refuses_batch_with_a_kept_worktree(self):
        clean = self.add_worktree("wt-clean")
        dirty = self.add_worktree("wt-dirty")
        (dirty / "tracked").write_text("dirty", encoding="utf-8")
        result = self.cli("cleanup", "--confirm", clean, dirty, code=1)
        self.assertIn("保留", result.stderr)
        self.assertTrue(clean.is_dir())
        self.assertTrue(dirty.is_dir())

    def test_cleanup_refuses_symlinked_copy_back_destination(self):
        worktree = self.add_worktree()
        self.ignored_file(worktree, "output/new", b"keep safe")
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        (self.repo / "output").symlink_to(elsewhere, target_is_directory=True)
        result = self.cli("cleanup", "--confirm", worktree, code=1)
        self.assertIn("symlink", result.stderr)
        self.assertTrue(worktree.is_dir())
        self.assertFalse((elsewhere / "new").exists())


if __name__ == "__main__":
    unittest.main()
