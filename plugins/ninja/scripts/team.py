#!/usr/bin/env python3
"""/team continuous mode: state CLI and Stop hook for the brain session.

State lives under ~/.claude/teams (override with CLAUDE_TEAM_DIR):

  <slug>/state.json     team state (brain session, deadline, lines, rounds)
  <slug>/STOP           present once the team has ended or was stopped
  .sessions/<sid>       maps a brain session id to its active team slug

The Stop hook only acts for a session that has an active team; for every
other session it exits silently without reading anything but one missing file.
"""

import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta
import hashlib
import json
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import traceback

try:
    import fcntl
except ImportError:  # Windows: no advisory locks; state writes stay atomic.
    fcntl = None


LINE_STATES = ("running", "waiting-user", "done", "cancelled")
END_REASONS = {
    "user-stop": "使用者停止",
    "done": "目標達成",
    "deadline": "已到截止時間",
    "max-rounds": "已達回合上限",
    "idle": "連續多回合沒有進展",
}
SLUG_RE = r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}"
LINE_RE = r"[a-z0-9-]{1,40}"
JOB_RE = r"[A-Za-z0-9_-]{1,80}"


# ---------- time ----------

def parse_deadline(spec, now, *, reject_past=False):
    spec = spec.strip().lower()
    if spec in {"stop", "none"}:
        return None
    if re.fullmatch(r"\d{2}:\d{2}", spec):
        clock = datetime.strptime(spec, "%H:%M")
        deadline = now.replace(hour=clock.hour, minute=clock.minute, second=0, microsecond=0)
        return deadline + timedelta(days=1) if deadline < now else deadline
    if re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", spec):
        deadline = datetime.strptime(spec, "%Y-%m-%d %H:%M")
        if reject_past and deadline.timestamp() < now.timestamp():
            raise ValueError(spec)
        return deadline
    duration = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?", spec)
    if duration and spec:
        hours, minutes = (int(part or 0) for part in duration.groups())
        return datetime.fromtimestamp(now.timestamp() + hours * 3600 + minutes * 60)
    raise ValueError(spec)


def deadline_text(state):
    if state["deadline"] is None:
        return "直到使用者停止"
    return datetime.fromisoformat(state["deadline"]).astimezone().strftime("%Y-%m-%d %H:%M:%S")


def remaining_seconds(state, now):
    if state["deadline"] is None:
        return None
    return max(0, math.ceil(datetime.fromisoformat(state["deadline"]).timestamp() - now.timestamp()))


def remaining_text(seconds):
    if seconds is None:
        return "直到使用者停止"
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours} 小時 {minutes} 分 {seconds} 秒"


def now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


# ---------- storage ----------

def teams_root():
    return Path(os.environ.get("CLAUDE_TEAM_DIR") or "~/.claude/teams").expanduser().absolute()


def valid_sid(sid):
    return isinstance(sid, str) and sid not in {"", ".", ".."} and "/" not in sid \
        and "\\" not in sid and "\x00" not in sid


def session_file(sid):
    return teams_root() / ".sessions" / sid


def read_json(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} 格式錯誤")
    return data


def write_text_atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    output = tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}-", delete=False
    )
    temporary = Path(output.name)
    try:
        with output:
            output.write(text)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def write_json(path, data):
    write_text_atomic(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


@contextmanager
def team_lock(directory):
    # Serialize read-modify-write so the Stop hook never overwrites a CLI update.
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".lock").open("a") as lock:
        if fcntl is not None:
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def session_team(sid):
    """Slug of the active team this session is the brain of, or None."""
    try:
        slug = session_file(sid).read_text(encoding="utf-8").strip()
    except (FileNotFoundError, NotADirectoryError):
        return None
    return slug if re.fullmatch(SLUG_RE, slug) else None


# ---------- lifecycle ----------

def end(directory, state, reason):
    state.update(status="ended", end_reason=reason, ended_at=now_iso())
    (directory / "STOP").touch()
    write_json(directory / "state.json", state)
    marker = session_file(state["brain_sid"])
    if session_team(state["brain_sid"]) == state["slug"]:
        marker.unlink(missing_ok=True)


def start(args, sid, parser):
    now = datetime.now()
    try:
        deadline = parse_deadline(args.until, now)
    except (OverflowError, OSError, ValueError):
        parser.error("無效的 --until，請用 HH:MM、YYYY-MM-DD HH:MM、1h30m、stop 或 none")
    directory = teams_root() / args.team
    with team_lock(directory):
        current = read_json(directory / "state.json")
        if current is not None and not args.force:
            parser.error("團隊 slug 已使用過，換新 slug 或加 --force")
        previous = session_team(sid)
        if previous and previous != args.team and not args.force:
            parser.error(f"此 session 已有進行中的團隊 {previous}，請先 stop 或加 --force")
        state = {
            "slug": args.team,
            "brain_sid": sid,
            "goal": args.goal,
            "done_criteria": args.done,
            "repo": str(Path(args.repo).expanduser().resolve()) if args.repo else str(Path.cwd()),
            "created_at": now_iso(),
            "deadline": deadline.astimezone().isoformat(timespec="seconds") if deadline else None,
            "max_rounds": args.max_rounds,
            "idle_limit": args.idle_limit,
            "rounds": 0,
            "idle": 0,
            "fingerprint": None,
            "status": "active",
            "end_reason": None,
            "ask_once": False,
            "lines": {},
        }
        # Keep STOP in place until both records exist, so child sessions never
        # see a half-written active team.
        (directory / "STOP").touch()
        write_json(directory / "state.json", state)
        write_text_atomic(session_file(sid), args.team + "\n")
        (directory / "STOP").unlink(missing_ok=True)
    if previous and previous != args.team:
        old = teams_root() / previous
        with team_lock(old):
            old_state = read_json(old / "state.json")
            if old_state and old_state["status"] == "active":
                end(old, old_state, "user-stop")
    print(f"團隊目錄：{directory}\n截止：{deadline_text(state)}")


def require_active(sid, parser):
    slug = session_team(sid)
    if slug is None:
        parser.error("此 session 沒有進行中的團隊")
    return slug, teams_root() / slug


def update_deadline(args, sid, parser):
    """Change only the deadline of this session's active team; lines stay as they are."""
    inactive = "此 session 沒有進行中的團隊，請用 start 啟動"
    slug = session_team(sid)
    if slug is None:
        parser.error(inactive)
    directory = teams_root() / slug
    now = datetime.now()
    with team_lock(directory):
        state = read_json(directory / "state.json")
        if not state or state["status"] != "active":
            parser.error(inactive)
        if state["brain_sid"] != sid:
            parser.error("此 session 已不是團隊的大腦 session")
        try:
            deadline = parse_deadline(args.spec, now, reject_past=True)
        except (OverflowError, OSError, ValueError):
            parser.error("無效的 until，請用 HH:MM、YYYY-MM-DD HH:MM、1h30m、stop 或 none（日期時間須為未來）")
        state["deadline"] = deadline.astimezone().isoformat(timespec="seconds") if deadline else None
        write_json(directory / "state.json", state)
    text = deadline_text(state)
    if deadline is not None:
        text += f"（剩餘 {remaining_text(remaining_seconds(state, now))}）"
    print(f"截止：{text}")


def stop(args, sid, parser):
    slug = args.team or session_team(sid)
    if slug is None:
        return
    directory = teams_root() / slug
    reason = "done" if args.done else "user-stop"
    with team_lock(directory):
        state = read_json(directory / "state.json")
        if state and state["status"] == "active":
            end(directory, state, reason)
            print(f"已結束團隊 {slug}：{END_REASONS[reason]}")


def ask(sid, parser):
    slug, directory = require_active(sid, parser)
    with team_lock(directory):
        state = read_json(directory / "state.json")
        if not state or state["status"] != "active":
            parser.error("此 session 沒有進行中的團隊")
        state["ask_once"] = True
        write_json(directory / "state.json", state)


def update_line(args, sid, parser):
    slug, directory = require_active(sid, parser)
    with team_lock(directory):
        state = read_json(directory / "state.json")
        if not state or state["status"] != "active":
            parser.error("此 session 沒有進行中的團隊")
        lines = state["lines"]
        if args.add_job is not None and args.name not in lines:
            parser.error(f"找不到工作線 {args.name}")
        line = lines.setdefault(args.name, {})
        if args.state is not None:
            line["state"] = args.state
        job_ids = [args.add_job] if args.add_job is not None else args.job
        line["jobs"] = list(dict.fromkeys([*line.get("jobs", []), *job_ids]))
        line["updated_at"] = now_iso()
        write_json(directory / "state.json", state)


def load_usage_module():
    import importlib.util

    spec = importlib.util.spec_from_file_location("team_usage", Path(__file__).resolve().with_name("team-usage.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def line_job_statuses(state, names=None):
    """{line: {subagent id: completed|running|unknown|missing}} for the given (default: all) lines."""
    lines = state.get("lines", {})
    wanted = [name for name in (lines if names is None else names) if lines[name].get("jobs")]
    if not wanted:
        return {}
    usage = load_usage_module()
    statuses = {}
    for name in wanted:
        statuses[name] = {}
        for job in lines[name]["jobs"]:
            found = usage.subagent(state["brain_sid"], job)
            statuses[name][job] = found["status"] if found else "missing"
    return statuses


def format_line_jobs(statuses):
    return ", ".join(f"{job}: {status}" for job, status in statuses.items())


def status(args, sid, parser):
    slug = args.team or session_team(sid)
    state = read_json(teams_root() / slug / "state.json") if slug else None
    if not state:
        parser.error("找不到團隊狀態")
    seconds = remaining_seconds(state, datetime.now())
    if args.json:
        print(json.dumps({**state, "remaining_seconds": seconds}, ensure_ascii=False))
        return
    print(
        f"團隊：{state['slug']}（{state['status']}）\n目標：{state['goal']}\n"
        f"截止：{deadline_text(state)}（剩餘 {remaining_text(seconds)}）\n"
        f"回合：{state['rounds']}/{state['max_rounds']}  閒置：{state['idle']}/{state['idle_limit']}"
    )
    try:
        statuses = line_job_statuses(state)
    except Exception:
        statuses = {}
    print("工作線\t狀態\t更新時間\tSubagents")
    for name, line in sorted(state["lines"].items()):
        jobs = format_line_jobs(statuses.get(name, {})) or ", ".join(line.get("jobs", [])) or "-"
        print(name, line.get("state", "-"), line["updated_at"], jobs, sep="\t")


def team_check(slug):
    """Exit 0 when a child session may start new work for this team, 3 otherwise."""
    directory = teams_root() / slug
    try:
        state = read_json(directory / "state.json")
        if state is None:
            reason = "找不到團隊"
        elif state["status"] != "active":
            reason = "團隊已結束"
        elif (directory / "STOP").exists():
            reason = END_REASONS["user-stop"]
        else:
            seconds = remaining_seconds(state, datetime.now())
            if seconds != 0:
                print(f"ok, remaining {remaining_text(seconds)}")
                return 0
            reason = END_REASONS["deadline"]
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        reason = "團隊紀錄無法讀取"
    print(reason)
    return 3


# ---------- Stop hook ----------

def git_output(repo, *args):
    try:
        return subprocess.check_output(
            ["git", "-C", repo, *args], stderr=subprocess.DEVNULL, timeout=0.75,
            env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
        )
    except (OSError, subprocess.SubprocessError):
        return b""


def fingerprint(repo):
    refs = git_output(repo, "for-each-ref", "--format=%(refname) %(objectname)")
    porcelain = git_output(repo, "status", "--porcelain")
    return hashlib.sha256(refs + b"\0" + porcelain).hexdigest()


def active_lines(state):
    """Return (busy, finished): whether any line still works, and running lines whose subagents all finished.

    A running line without subagents, or with one still running or of unknown status, counts as busy;
    only an explicit "finished" from every attached subagent hands the line back to the brain.
    """
    lines = state["lines"]
    if any(line.get("state") == "waiting-user" for line in lines.values()):
        return True, []
    running = [name for name, line in lines.items() if line.get("state") == "running"]
    if any(not lines[name].get("jobs") for name in running):
        return True, []
    statuses = line_job_statuses(state, running)
    finished = []
    for name in running:
        if any(status != "completed" for status in statuses.get(name, {}).values()):
            return True, []
        finished.append(name)
    return False, sorted(finished)


def display_path(path):
    try:
        return str(Path("~") / path.relative_to(Path.home().absolute()))
    except ValueError:
        return str(path)


def end_hook(directory, state, reason):
    end(directory, state, reason)
    message = f"/team 持續模式結束：{END_REASONS[reason]}。{display_path(directory / 'TEAM.md')}"
    return {"systemMessage": message}


def hook_stop(sid):
    if not valid_sid(sid):
        return None
    slug = session_team(sid)
    if slug is None:
        return None
    directory = teams_root() / slug
    with team_lock(directory):
        state = read_json(directory / "state.json")
        if not state or state["status"] != "active" or state["brain_sid"] != sid:
            return None
        if (directory / "STOP").exists():
            return end_hook(directory, state, "user-stop")
        if remaining_seconds(state, datetime.now()) == 0:
            return end_hook(directory, state, "deadline")
        if state["rounds"] >= state["max_rounds"]:
            return end_hook(directory, state, "max-rounds")
        if state["ask_once"]:
            state["ask_once"] = False
            write_json(directory / "state.json", state)
            return None
        busy, finished = active_lines(state)
        if busy:
            # Lines are working: let the brain rest until a subagent or session notification wakes it.
            state.update(idle=0, fingerprint=None)
            write_json(directory / "state.json", state)
            return None
        current = fingerprint(state["repo"])
        state["idle"] = state["idle"] + 1 if current == state["fingerprint"] else 0
        state["fingerprint"] = current
        if state["idle"] >= state["idle_limit"]:
            return end_hook(directory, state, "idle")
        state["rounds"] += 1
        write_json(directory / "state.json", state)
        plan = display_path(directory / "TEAM.md")
        prefix = f"Next team round ({slug}, round {state['rounds']}): "
        if finished:
            reason = (
                f"{prefix}subagents finished on lines {', '.join(finished)}. "
                f"Verify, update TEAM.md, regenerate the board, then dispatch or mark lines done. "
                f"Read {plan} and follow /team."
            )
        else:
            reason = f"{prefix}read {plan} and follow /team continuous mode."
        return {"decision": "block", "reason": reason}


def notify(message):
    if os.environ.get("CLAUDE_TEAM_NO_NOTIFY") == "1" or sys.platform != "darwin":
        return
    script = f'display notification {json.dumps(message, ensure_ascii=False)} with title "Claude /team"'
    try:
        subprocess.Popen(
            ["osascript", "-e", script], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=True,
        )
    except (OSError, subprocess.SubprocessError):
        pass


def hook_timeout(signum, frame):
    raise RuntimeError("team hook timed out")


def run_hook():
    # Fail open: any error or timeout lets the session stop normally.
    use_alarm = hasattr(signal, "setitimer")
    if use_alarm:
        signal.signal(signal.SIGALRM, hook_timeout)
        signal.setitimer(signal.ITIMER_REAL, 2.4)
    try:
        payload = json.load(sys.stdin)
        result = hook_stop(payload.get("session_id") if isinstance(payload, dict) else None)
        if result:
            print(json.dumps(result, ensure_ascii=False), flush=True)
            if "systemMessage" in result:
                notify(result["systemMessage"])
    except Exception:
        if use_alarm:
            signal.setitimer(signal.ITIMER_REAL, 0)
        try:
            root = teams_root()
            if root.is_dir():
                with (root / "hook-error.log").open("a", encoding="utf-8") as output:
                    traceback.print_exc(file=output)
        except OSError:
            pass
    finally:
        if use_alarm:
            signal.setitimer(signal.ITIMER_REAL, 0)


# ---------- CLI ----------

def nonnegative_int(value):
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("請輸入非負整數")
    return number


def team_slug(value):
    if not re.fullmatch(SLUG_RE, value):
        raise argparse.ArgumentTypeError("slug 須為英數開頭，只含英數、點、底線、連字號，最多 80 字")
    return value


def line_name(value):
    if not re.fullmatch(LINE_RE, value):
        raise argparse.ArgumentTypeError("工作線名稱須為 1 到 40 個小寫英文字母、數字或連字號")
    return value


def job_id(value):
    if not re.fullmatch(JOB_RE, value):
        raise argparse.ArgumentTypeError("subagent id 只能含英數、底線、連字號，最多 80 字")
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="action", required=True)
    start_args = commands.add_parser("start", help="啟動團隊持續模式")
    start_args.add_argument("--team", type=team_slug, required=True, help="團隊 slug")
    start_args.add_argument("--goal", required=True, help="整體目標")
    start_args.add_argument("--until", required=True, help="HH:MM、YYYY-MM-DD HH:MM、3h、90m 或 stop")
    start_args.add_argument("--done", default="", help="驗收條件")
    start_args.add_argument("--repo", help="整合用 Git 工作目錄，預設為當前目錄")
    start_args.add_argument("--max-rounds", type=nonnegative_int, default=300, help="回合上限")
    start_args.add_argument("--idle-limit", type=nonnegative_int, default=3, help="連續無進展回合上限")
    start_args.add_argument("--force", action="store_true", help="重用 slug 或取代本 session 進行中的團隊")
    until_args = commands.add_parser("until", help="只改進行中團隊的截止時間")
    until_args.add_argument("spec", help="HH:MM、YYYY-MM-DD HH:MM、3h、90m、stop 或 none")
    stop_args = commands.add_parser("stop", help="結束團隊持續模式")
    stop_args.add_argument("--done", action="store_true", help="標記為目標達成")
    stop_args.add_argument("--team", type=team_slug, help="指定團隊（預設本 session 的團隊）")
    commands.add_parser("ask", help="下一次 Stop 放行一次，等待使用者回答")
    status_args = commands.add_parser("status", help="顯示團隊狀態與工作線")
    status_args.add_argument("--team", type=team_slug, help="指定團隊（預設本 session 的團隊）")
    status_args.add_argument("--json", action="store_true", help="輸出 JSON")
    line_args = commands.add_parser("line", help="更新工作線狀態")
    line_args.add_argument("name", type=line_name, help="工作線名稱")
    line_action = line_args.add_mutually_exclusive_group(required=True)
    line_action.add_argument("state", nargs="?", choices=LINE_STATES, help="工作線狀態")
    line_action.add_argument("--add-job", type=job_id, metavar="ID", help="只附加 subagent id，不變更狀態")
    line_args.add_argument("--job", type=job_id, metavar="ID", action="append", default=[],
                           help="附加 subagent id（Agent 工具回傳的 agentId），可重複")
    check_args = commands.add_parser("team-check", help="各線開始新一批工作前確認團隊仍可繼續")
    check_args.add_argument("--team", type=team_slug, required=True, help="團隊 slug")
    commands.add_parser("hook-stop", help="處理 Stop hook（由 hooks.json 呼叫）")
    for command in (start_args, until_args, stop_args, status_args, line_args, commands.choices["ask"]):
        command.add_argument("--sid", help="覆寫 CLAUDE_CODE_SESSION_ID")
    args = parser.parse_args()

    if args.action == "hook-stop":
        run_hook()
        return
    if args.action == "team-check":
        sys.exit(team_check(args.team))
    sid = args.sid if args.sid is not None else os.environ.get("CLAUDE_CODE_SESSION_ID")
    explicit_team = args.action in {"stop", "status"} and args.team
    if not valid_sid(sid) and not explicit_team:
        parser.error("請設定有效的 CLAUDE_CODE_SESSION_ID 或指定 --sid")
    if args.action == "start":
        start(args, sid, parser)
    elif args.action == "until":
        update_deadline(args, sid, parser)
    elif args.action == "stop":
        stop(args, sid, parser)
    elif args.action == "ask":
        ask(sid, parser)
    elif args.action == "line":
        if args.add_job is not None and args.job:
            line_args.error("--job 須與工作線狀態一起指定")
        update_line(args, sid, line_args)
    else:
        status(args, sid, parser)


if __name__ == "__main__":
    main()
