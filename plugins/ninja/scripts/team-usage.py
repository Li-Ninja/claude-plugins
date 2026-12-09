#!/usr/bin/env python3
"""Measure weighted token usage from Claude Code transcripts (brain session and its subagents)."""

import argparse
from datetime import datetime, timezone
import glob
import json
import os
from pathlib import Path
import re
import sys


WEIGHTS_IN_TENTHS = {
    "input_tokens": 10,
    "cache_creation_input_tokens": 20,
    "cache_read_input_tokens": 1,
    "output_tokens": 50,
}


def valid_path_component(value):
    return (
        isinstance(value, str) and value not in {"", ".", ".."}
        and "/" not in value and "\x00" not in value
    )


def parse_timestamp(value):
    if not isinstance(value, str):
        raise ValueError("expected an ISO8601 timestamp")
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    # Naive times use local time, as in team.py.
    return datetime.fromisoformat(value).astimezone(timezone.utc)


def read_usage(line, since):
    entry = json.loads(line.decode("utf-8"))
    if not isinstance(entry, dict):
        raise ValueError("expected a transcript entry")
    if entry.get("type") != "assistant":
        return None
    if since is not None and parse_timestamp(entry.get("timestamp")) < since:
        return None
    message = entry.get("message")
    if not isinstance(message, dict) or not isinstance(message.get("id"), str) or not message["id"]:
        raise ValueError("missing assistant message ID")
    usage = message.get("usage")
    if not isinstance(usage, dict):
        raise ValueError("missing assistant message usage")
    tokens = {field: usage.get(field, 0) for field in WEIGHTS_IN_TENTHS}
    if any(type(count) is not int or count < 0 for count in tokens.values()):
        raise ValueError("expected nonnegative integer token counts")
    return message["id"], tokens


def human_total(total):
    for size, suffix in ((1_000_000_000_000, "T"), (1_000_000_000, "B"), (1_000_000, "M"), (1_000, "K")):
        if total >= size:
            return f"{total / size:.1f}{suffix}"
    return f"{total:g}"


AGENT_ID = re.compile(r"(?:agent-)?([A-Za-z0-9_-]{1,80})")


def projects_root(projects_dir=None):
    return Path(projects_dir or os.environ.get("CLAUDE_PROJECTS_DIR") or "~/.claude/projects").expanduser()


def subagent(sid, agent_id, projects_dir=None):
    """Return {"status", "last_activity"} for a subagent of session sid, or None if not found.

    status is "completed" or "running" from the subagent's meta file, "unknown" when unreadable.
    last_activity is the transcript mtime (epoch seconds) or None.
    """
    match = AGENT_ID.fullmatch(agent_id) if isinstance(agent_id, str) else None
    if not valid_path_component(sid) or match is None:
        return None
    stem = f"agent-{match[1]}"
    for directory in sorted(projects_root(projects_dir).glob(f"*/{glob.escape(sid)}/subagents")):
        meta, transcript = directory / f"{stem}.meta.json", directory / f"{stem}.jsonl"
        if not meta.exists() and not transcript.exists():
            continue
        status = "unknown"
        try:
            finished = json.loads(meta.read_text(encoding="utf-8")).get("finished")
            if isinstance(finished, bool):
                status = "completed" if finished else "running"
        except (OSError, ValueError, AttributeError, RecursionError):
            pass
        try:
            last = transcript.stat().st_mtime
        except OSError:
            last = None
        return {"status": status, "last_activity": last}
    return None


def measure(sid, since=None, projects_dir=None, subagents=True) -> dict:
    """Return raw token totals, weighted, weighted_human, messages and malformed_lines.

    Raise FileNotFoundError if no matching transcript exists.
    """
    if not valid_path_component(sid):
        raise ValueError("invalid session ID")
    cutoff = parse_timestamp(since) if since is not None else None
    projects = projects_root(projects_dir)
    session = glob.escape(sid)
    paths = sorted(projects.glob(f"*/{session}.jsonl"))
    if subagents:
        paths.extend(sorted(projects.glob(f"*/{session}/subagents/*.jsonl")))

    found = False
    malformed = 0
    messages = {}
    for path in paths:
        if not path.is_file():
            continue
        try:
            stream = path.open("rb")
        except FileNotFoundError:
            continue
        with stream:
            found = True
            for line in stream:
                try:
                    entry = read_usage(line, cutoff)
                except (ValueError, OSError, OverflowError, RecursionError):
                    malformed += 1
                    continue
                if entry is not None:
                    message_id, tokens = entry
                    previous = messages.get(message_id)
                    if previous is None or tokens["output_tokens"] > previous["output_tokens"]:
                        messages[message_id] = tokens
    if not found:
        raise FileNotFoundError(f"找不到 session {sid} 的 transcript")

    totals = dict.fromkeys(WEIGHTS_IN_TENTHS, 0)
    for tokens in messages.values():
        for field, count in tokens.items():
            totals[field] += count
    weighted = sum(totals[field] * weight for field, weight in WEIGHTS_IN_TENTHS.items()) / 10
    return {
        **totals,
        "weighted": weighted,
        "weighted_human": human_total(weighted),
        "messages": len(messages),
        "malformed_lines": malformed,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--sid", required=True)
    parser.add_argument("--since", metavar="ISO8601")
    parser.add_argument("--no-subagents", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        usage = measure(args.sid, since=args.since, subagents=not args.no_subagents)
    except (OSError, ValueError, OverflowError, RuntimeError) as error:
        print(error, file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(usage))
    else:
        for field in WEIGHTS_IN_TENTHS:
            print(f"{field}\t{usage[field]:,}")
        weighted = f"{usage['weighted']:,.1f}".removesuffix(".0")
        print(f"weighted\t{weighted} ({usage['weighted_human']})")
        print(f"messages\t{usage['messages']:,}")
        print(f"malformed lines skipped\t{usage['malformed_lines']:,}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
