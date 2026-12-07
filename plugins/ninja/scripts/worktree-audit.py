#!/usr/bin/env python3
"""Audit Claude scratch worktrees and remove only explicitly confirmed candidates."""

import argparse
from collections import Counter
from fnmatch import fnmatchcase
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile


GIB = 1024 ** 3
DELETE = "可刪"
KEEP = "保留"
PRUNE = "可 prune"
GRACE_SECONDS = 60


def git(repo, *args):
    command = ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", repo, *args]
    env = {**os.environ, "GIT_NO_LAZY_FETCH": "1"}
    for key in ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        env.pop(key, None)
    result = subprocess.run(command, capture_output=True, env=env)
    if result.returncode:
        raise ValueError(os.fsdecode(result.stderr).strip() or f"git {args[0]} failed in {repo}")
    return os.fsdecode(result.stdout)


def worktrees(repo):
    entries = []
    fields = {}
    for line in git(repo, "worktree", "list", "--porcelain", "-z").split("\0"):
        if line:
            key, _, value = line.partition(" ")
            fields[key] = value
        elif fields:
            entries.append(fields)
            fields = {}
    return entries


def scratch_session(path):
    for prefix in {Path("/tmp").resolve(), Path("/private/tmp").resolve()}:
        if path.is_relative_to(prefix):
            parts = path.relative_to(prefix).parts
            if len(parts) >= 3 and parts[0].startswith("claude-") and "scratchpad" in parts[1:-1]:
                if len(parts) >= 5 and parts[1] == "s":
                    return parts[2]
                return ""
    return None


def read_config(main, explicit):
    path = explicit.expanduser() if explicit else main / ".claude/worktree-audit.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        if explicit:
            raise
        data = {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a JSON object")
    roots = data.get("scan_roots", ["."])
    excludes = data.get("exclude_globs", [])
    for key, values in (("scan_roots", roots), ("exclude_globs", excludes)):
        if not isinstance(values, list) or not all(isinstance(v, str) and v and "\0" not in v for v in values):
            raise ValueError(f"{path}: {key} must be a list of nonempty strings")
    roots = set(map(Path, roots))
    if any(root.is_absolute() or ".." in root.parts for root in roots):
        raise ValueError(f"{path}: scan_roots must be relative directories within the checkout")
    return sorted(root for root in roots if not any(p in roots for p in root.parents)), excludes


def team_notes(team):
    if not team:
        return {}
    directory = Path(os.environ.get("CLAUDE_TEAM_DIR") or "~/.claude/teams").expanduser() / team
    return {
        path.stem: path.read_text(encoding="utf-8", errors="replace")
        for path in sorted(directory.glob("*.md"))
    }


def owner(path, sid, notes):
    aliases = {str(path), str(path).removeprefix("/private")}
    name = re.compile(rf"(?<![\w.-]){re.escape(path.name)}(?![\w.-])")
    matches = []
    for line, content in notes.items():
        if any(alias in content for alias in aliases):
            strength = 3
        elif sid and re.search(rf"(?<![\w-]){re.escape(sid)}(?![\w-])", content):
            strength = 2
        elif name.search(content):
            strength = 1
        else:
            continue
        matches.append(((strength, line != "TEAM"), line))
    if not matches:
        return "unknown"
    best = max(score for score, _ in matches)
    lines = [line for score, line in matches if score == best]
    if len(lines) != 1:
        return "unknown"
    return "brain" if lines[0] == "TEAM" else lines[0]


def process_cwds():
    if os.environ.get("WORKTREE_AUDIT_NO_LSOF") == "1":
        return [], None
    try:
        result = subprocess.run(["lsof", "-a", "-d", "cwd", "-Fpn"], capture_output=True, timeout=20)
        if result.returncode and (result.returncode != 1 or not result.stdout):
            return [], f"lsof failed (exit {result.returncode})"
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [], f"lsof failed: {exc}"
    processes = []
    pid = ""
    for line in os.fsdecode(result.stdout).split("\n"):
        if line.startswith("p"):
            pid = line[1:]
        elif line.startswith("n/") and pid and pid != str(os.getpid()):
            processes.append((pid, Path(line[1:]).resolve()))
    return processes, None


def branch_reachability(repo, head):
    refs = git(repo, "branch", "-a", "--contains", head, "--format=%(refname)%09%(symref)")
    branches = []
    on_main = False
    for line in refs.splitlines():
        ref, _, target = line.partition("\t")
        if target:
            continue
        if ref.startswith("refs/heads/"):
            branch = name = ref.removeprefix("refs/heads/")
        elif ref.startswith("refs/remotes/"):
            branch = ref.removeprefix("refs/remotes/")
            name = branch.partition("/")[2]
        else:
            continue
        branches.append(branch)
        on_main |= name in {"main", "master"}
    return ("merged-main" if on_main else "on-branch" if branches else "unreachable"), branches


def ignored_files(worktree, roots, excludes):
    def excluded(rel):
        return any(fnmatchcase(rel, pattern) for pattern in excludes)

    def walk_error(exc):
        raise exc

    prefix_length = len(str(worktree)) + 1
    raw = git(worktree, "ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z")
    for ignored in filter(None, raw.split("\0")):
        reported = Path(ignored)
        for root in roots:
            if reported.is_relative_to(root):
                seed = reported
            elif ignored.endswith("/") and root.is_relative_to(reported):
                seed = root
            else:
                continue
            if excludes and any(excluded(rel.as_posix()) for rel in (seed, *seed.parents)):
                continue
            path = worktree / seed
            if path.resolve() != path:
                continue
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISREG(info.st_mode):
                yield str(seed), info
            elif stat.S_ISDIR(info.st_mode):
                for directory, subdirs, files in os.walk(path, onerror=walk_error, followlinks=False):
                    if excludes:
                        subdirs[:] = [
                            name for name in subdirs
                            if not excluded(os.path.relpath(os.path.join(directory, name), worktree))
                        ]
                    for name in files:
                        filename = os.path.join(directory, name)
                        rel = filename[prefix_length:]
                        if excludes and excluded(rel):
                            continue
                        info = os.lstat(filename)
                        if stat.S_ISREG(info.st_mode):
                            yield rel, info
            if seed == reported:
                break


def ignored_changes(worktree, main, creation, roots, excludes):
    size = 0
    copy_back = []
    differs = []
    for rel, info in ignored_files(worktree, roots, excludes):
        is_new = max(info.st_mtime, getattr(info, "st_birthtime", 0)) > creation + GRACE_SECONDS
        # Preserve missing files modified during the grace period as well.
        if not is_new and info.st_mtime <= creation:
            continue
        if is_new:
            size += info.st_size
        item = {"path": rel, "size_bytes": info.st_size}
        try:
            original = (main / rel).lstat()
        except FileNotFoundError:
            copy_back.append(item)
        else:
            if is_new and original.st_size != info.st_size:
                differs.append({**item, "main_size_bytes": original.st_size})
    return size, sorted(copy_back, key=lambda item: item["path"]), sorted(differs, key=lambda item: item["path"])


class Audit:
    def __init__(self, repo, config=None, team=None):
        self.entries = worktrees(repo.expanduser())
        if not self.entries or "bare" in self.entries[0]:
            raise ValueError("A primary checkout is required")
        self.main = Path(self.entries[0]["worktree"]).resolve(strict=True)
        self.common = Path(git(self.main, "rev-parse", "--path-format=absolute", "--git-common-dir").rstrip("\n")).resolve()
        self.roots, self.excludes = read_config(self.main, config)
        self.notes = team_notes(team)
        self.other = 0
        self.candidates = {}
        registered = {Path(entry["worktree"]).resolve() for entry in self.entries}
        session_root = (self.main / ".claude/worktrees").resolve()
        for entry in self.entries[1:]:
            registered_path = Path(entry["worktree"])
            path = registered_path.resolve()
            sid = scratch_session(path)
            if path.is_relative_to(session_root) or registered_path.is_relative_to(self.main / ".claude/worktrees"):
                kind = "session"
            elif sid is not None:
                kind = "scratch"
            elif "prunable" in entry and not path.exists():
                kind = "other"
            else:
                self.other += 1
                continue
            self.candidates[path] = (entry, kind, sid, any(
                other != path and other.is_relative_to(path) for other in registered
            ))
        self.other += 1

    def inspect(self, paths):
        rows = [self.inspect_one(path) for path in paths]
        scratch = [
            (path, row) for path, row in zip(paths, rows)
            if row["kind"] == "scratch" and row["verdict"] != PRUNE
        ]
        if not scratch:
            return rows, []
        warnings = []
        processes, lsof_error = process_cwds()
        if lsof_error:
            warnings.append(lsof_error)
        for path, row in scratch:
            row["processes"] = [pid for pid, cwd in processes if cwd.is_relative_to(path)]
            reasons = row["reasons"]
            if lsof_error:
                reasons.append("could not check process cwd")
            if row["processes"]:
                reasons.append("process cwd inside worktree")
            if reasons:
                row["verdict"] = KEEP
        return rows, warnings

    def inspect_one(self, path):
        entry, kind, sid, has_nested = self.candidates[path]
        branch = entry.get("branch", "").removeprefix("refs/heads/") or None
        head = entry.get("HEAD")
        report = {
            "path": str(path), "kind": kind, "scratchpad_id": sid or None,
            "owner": owner(path, sid, self.notes) if kind == "scratch" else "unknown",
            "head": head, "branch": branch, "reachability": None, "contains_branches": [],
            "verdict": KEEP, "reasons": [], "notes": [], "tracked_dirty": None,
            "untracked_count": 0, "untracked": [], "copy_back": [], "differs": [],
            "reclaimable_bytes": 0, "processes": [],
        }
        reasons = report["reasons"]
        if "prunable" in entry and not path.exists() and "locked" not in entry:
            report["verdict"] = PRUNE
            reasons.append(entry["prunable"] or "worktree path missing")
            return report
        if kind == "session":
            reasons.append("session worktree, app-managed")
            return report
        if "locked" in entry:
            reasons.append("worktree locked")
        if has_nested:
            reasons.append("contains another registered worktree")
        if not path.is_dir() or not head:
            reasons.append("worktree path or HEAD missing")
            return report

        try:
            git_dir = Path(git(path, "rev-parse", "--absolute-git-dir").rstrip("\n")).resolve()
            if git_dir.parent != self.common / "worktrees":
                raise ValueError("linked worktree metadata is outside the common Git directory")
            backlink = os.fsdecode((git_dir / "gitdir").read_bytes()).removesuffix("\n")
            if (git_dir / backlink).resolve() != path / ".git":
                raise ValueError("linked worktree metadata does not match the registered path")
            if git(path, "rev-parse", "--verify", "HEAD").strip() != head:
                raise ValueError("worktree HEAD changed during the audit")
            metadata = git_dir.stat()
            creation = getattr(metadata, "st_birthtime", metadata.st_mtime)
            reachability, branches = branch_reachability(self.main, head)
            tracked = bool(git(path, "status", "--porcelain=v1", "-z", "-uno", "--ignore-submodules=none"))
            untracked = list(filter(None, git(path, "ls-files", "--others", "--exclude-standard", "-z").split("\0")))
            size, copy_back, differs = ignored_changes(path, self.main, creation, self.roots, self.excludes)
        except (OSError, ValueError) as exc:
            reasons.append(str(exc))
            return report

        report.update(
            reachability=reachability, contains_branches=branches, tracked_dirty=tracked,
            untracked_count=len(untracked), untracked=untracked[:20], copy_back=copy_back,
            differs=differs, reclaimable_bytes=size,
        )
        if reachability == "unreachable":
            reasons.append("HEAD unreachable from local and remote branches")
        if tracked:
            reasons.append("tracked modifications")
        if untracked:
            reasons.append(f"{len(untracked)} untracked non-ignored files")
        if not reasons:
            report["verdict"] = DELETE
        if reachability == "on-branch":
            report["notes"].append(f"移除 worktree 不刪分支 {branch or '、'.join(branches)}；需要時重建")
        if copy_back:
            report["notes"].append(f"刪前先複製 {len(copy_back)} 檔回主目錄")
        return report


def print_report(result):
    for row in result["worktrees"]:
        print(f"{row['verdict']}  {row['kind']}  {row['owner']}  {row['path']}")
        if row["head"]:
            branches = ", ".join(row["contains_branches"])
            print(f"  HEAD {row['head'][:8]}  {row['branch'] or 'detached'}  "
                  f"{row['reachability'] or '-'}  {branches}".rstrip())
        for reason in row["reasons"] + row["notes"]:
            print(f"  {reason}")
        if row["processes"]:
            print("  cwd PIDs " + ", ".join(row["processes"]))
        for filename in row["untracked"]:
            print(f"  untracked {filename!r}")
        for item in row["copy_back"]:
            print(f"  copy_back {item['path']!r} ({item['size_bytes']} B)")
        if row["differs"]:
            print(f"  differs {len(row['differs'])} files (see --json for paths and sizes)")
        if row["kind"] == "scratch":
            print(f"  estimated {row['reclaimable_bytes'] / GIB:.2f} GiB")
    print(f"Free {result['free_gib']:.2f} GiB")
    for warning in result["warnings"]:
        print(f"⚠ {warning}")
    print(f"可刪 {result['deletable_count']}  可 prune {result['prunable_count']}  "
          f"other {result['other_count']}  estimated reclaimable {result['reclaimable_bytes'] / GIB:.2f} GiB")


def report(audit, args):
    rows, warnings = audit.inspect(list(audit.candidates))
    df = subprocess.run(["df", "-kP", audit.main], capture_output=True, check=True, text=True)
    free = int(df.stdout.splitlines()[1].split()[3]) / (GIB // 1024)
    if free < args.min_free_gib:
        warnings.append(f"剩餘 {free:.2f} GiB < 門檻 {args.min_free_gib:g} GiB")
    counts = Counter(row["verdict"] for row in rows)
    result = {
        "repo": str(audit.main), "worktrees": rows, "other_count": audit.other, "free_gib": free,
        "min_free_gib": args.min_free_gib, "warnings": warnings, "deletable_count": counts[DELETE],
        "prunable_count": counts[PRUNE],
        "reclaimable_bytes": sum(row["reclaimable_bytes"] for row in rows if row["verdict"] == DELETE),
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_report(result)


def copy_file(worktree, main, relative):
    source = worktree / relative
    dest = main / relative
    if source.resolve() != source or dest.resolve() != dest:
        raise ValueError(f"copy-back path crosses a symlink: {relative!r}")
    before = source.lstat()
    if not stat.S_ISREG(before.st_mode):
        raise ValueError(f"copy-back source is no longer a regular file: {relative!r}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".worktree-audit-", dir=dest.parent) as directory:
        temporary = Path(directory) / "copy"
        result = subprocess.run(["cp", "-c", "-P", source, temporary], capture_output=True)
        if result.returncode:
            shutil.copy2(source, temporary, follow_symlinks=False)
        after = source.lstat()
        if (before.st_ino, before.st_ctime_ns, before.st_mtime_ns, before.st_size) != (
            after.st_ino, after.st_ctime_ns, after.st_mtime_ns, after.st_size
        ):
            raise ValueError(f"copy-back source changed during copy: {relative!r}")
        # Publish atomically. link fails if the destination already exists.
        os.link(temporary, dest, follow_symlinks=False)


def require_deletable(rows):
    failures = [
        f"{row['path']} ({row['verdict']}) " + "; ".join(row["reasons"])
        for row in rows if row["verdict"] != DELETE
    ]
    if failures:
        raise ValueError("Cleanup refused: " + "; ".join(failures))


def cleanup(audit, confirm, config):
    if not confirm:
        rows, warnings = audit.inspect(list(audit.candidates))
        print("Dry run. Use --confirm with the exact worktree paths to remove.")
        for row in rows:
            if row["verdict"] == DELETE:
                print(f"  remove {row['path']} (copy back {len(row['copy_back'])} files)")
                for item in row["copy_back"]:
                    print(f"    {item['path']!r}")
        print("  prune stale worktree registrations after removal")
        for warning in warnings:
            print(f"⚠ {warning}")
        return

    paths = list(dict.fromkeys(path.expanduser().resolve() for path in confirm))
    for path in paths:
        if path not in audit.candidates or audit.candidates[path][1] != "scratch":
            raise ValueError(f"Cleanup refused: {path} is not a registered scratch worktree")
    rows, _ = audit.inspect(paths)
    require_deletable(rows)
    copies = Counter(item["path"] for row in rows for item in row["copy_back"])
    conflicts = [name for name, count in copies.items() if count > 1]
    if conflicts:
        raise ValueError(f"Multiple worktrees need to copy back the same path: {conflicts[0]!r}")
    for path, row in zip(paths, rows):
        # Refresh registrations and activity before each removal in a batch.
        if len(paths) > 1:
            current = Audit(audit.main, config)
            if path not in current.candidates:
                raise ValueError(f"Cleanup refused: {path} is no longer registered")
            refreshed, _ = current.inspect([path])
            require_deletable(refreshed)
            row = refreshed[0]
        for item in row["copy_back"]:
            copy_file(path, audit.main, item["path"])
            print(f"Copied {item['path']!r}")
        if row["copy_back"]:
            current = Audit(audit.main, config)
            if path not in current.candidates:
                raise ValueError(f"Cleanup refused: {path} is no longer registered")
            refreshed, _ = current.inspect([path])
            require_deletable(refreshed)
            if refreshed[0]["copy_back"] or refreshed[0]["head"] != row["head"]:
                raise ValueError(f"Cleanup refused: {path} changed during copy-back")
        git(audit.main, "worktree", "remove", "--force", "--", str(path))
        print(f"Removed {path}")
    git(audit.main, "worktree", "prune")


def threshold(value):
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise argparse.ArgumentTypeError("Enter a nonnegative, finite GiB threshold")
    return number


def team_slug(value):
    if value in {"", ".", ".."} or Path(value).name != value:
        raise argparse.ArgumentTypeError("Enter a single team directory name")
    return value


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Team notes are read from ~/.claude/teams (override with CLAUDE_TEAM_DIR). "
               "Set WORKTREE_AUDIT_NO_LSOF=1 to skip process detection.",
    )
    commands = parser.add_subparsers(dest="action", required=True)
    audit_args = commands.add_parser("audit", help="Inspect worktrees and report disk usage")
    audit_args.add_argument("--team", type=team_slug, help="Look up owners in the team's Markdown files")
    audit_args.add_argument("--json", action="store_true", help="Print a JSON report")
    audit_args.add_argument("--min-free-gib", type=threshold, default=20, help="Free space warning threshold")
    cleanup_args = commands.add_parser("cleanup", help="Print the plan or remove confirmed scratch worktrees")
    cleanup_args.add_argument("--confirm", type=Path, nargs="+", metavar="WORKTREE")
    for command in (audit_args, cleanup_args):
        command.add_argument("--repo", type=Path, required=True, help="Git checkout to inspect")
        command.add_argument("--config", type=Path, help="Override the repo's .claude/worktree-audit.json")
    args = parser.parse_args()
    try:
        audit = Audit(args.repo, args.config, getattr(args, "team", None))
        if args.action == "audit":
            report(audit, args)
        else:
            cleanup(audit, args.confirm, args.config)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
