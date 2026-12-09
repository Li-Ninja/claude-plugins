#!/usr/bin/env python3
"""Generate a local HTML board from /team files and the brain's subagent transcripts."""

import argparse
from datetime import datetime
from html import escape
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time


USAGE_SPEC = importlib.util.spec_from_file_location(
    "team_usage", Path(__file__).resolve().with_name("team-usage.py"),
)
team_usage = importlib.util.module_from_spec(USAGE_SPEC)
USAGE_SPEC.loader.exec_module(team_usage)

OVERVIEW = ("目標", "階段", "repo", "整合分支", "大腦 sid")
TABLES = {
    "工作線": ("線", "目前工作", "分支", "最新 commit", "下一步", "狀態"),
    "等你決定": ("Q", "摘要", "建議", "線", "狀態"),
    "交辦表": ("U", "內容", "線", "狀態", "證據"),
    "Job 帳": ("job", "線", "開始", "狀態"),
}
LINE_NAMES = re.compile(r"[a-z0-9-]{1,40}")
FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
FINISHED_REQUESTS = {"完成", "已取消", "done", "cancelled"}


def plain(text):
    return re.sub(r"\[([^\[\]]*)\]\((?:[^()]|\([^()]*\))*\)", r"\1", text).replace("`", "").strip()


def read_keys(lines):
    values = {}
    for line in lines:
        match = re.fullmatch(r"\s*-\s+([^:：]+)[:：]\s*(.*)", line)
        if match:
            key, value = match.groups()
            values.setdefault(key.strip(), plain(value))
    return values


def cells(line):
    row = re.sub(r"^\||(?<!\\)\|$", "", line.strip())
    return [plain(cell.replace(r"\|", "|")) for cell in re.split(r"(?<!\\)\|", row)]


def read_table(lines, section, problems):
    required = TABLES[section]
    start = next((index for index, line in enumerate(lines) if "|" in line), None)
    if start is None:
        problems.append(f"{section}：缺少表頭")
        return []
    header = cells(lines[start])
    missing = [column for column in required if column not in header]
    repeated = [column for column in required if header.count(column) > 1]
    if missing:
        problems.append(f"{section}：表頭缺少欄位 {', '.join(missing)}")
    if repeated:
        problems.append(f"{section}：表頭重複欄位 {', '.join(repeated)}")
    if missing or repeated:
        return []

    indexes = {column: header.index(column) for column in required}
    last_required = max(indexes.values())
    records = []
    for line in lines[start + 1:]:
        if "|" not in line:
            break
        row = cells(line)
        if all(re.fullmatch(r":?-+:?", cell) for cell in row):
            continue
        if len(row) <= last_required:
            problems.append(f"{section}：資料列缺少欄位")
        records.append({column: row[index] if index < len(row) else "" for column, index in indexes.items()})
    return records


def parse_plan(source, slug, problems):
    title, current, fence = "", "", ""
    sections = {}
    for line in source.splitlines():
        marker = FENCE.fullmatch(line)
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2].strip():
                fence = ""
            continue
        if marker:
            fence = marker[1]
        elif line.startswith("# ") and not title:
            title = plain(line[2:])
        elif line.startswith("## "):
            current = line[3:].strip()
            if current in sections:
                problems.append(f"{current}：章節重複")
                current = ""
            elif current in ("概要", *TABLES):
                sections[current] = []
        elif current in sections:
            sections[current].append(line)

    if not title:
        problems.append("TEAM.md：缺少標題")
    for section in ("概要", *TABLES):
        if section not in sections:
            problems.append(f"{section}：缺少章節")
    overview = read_keys(sections.get("概要", []))
    if "概要" in sections:
        for key in OVERVIEW:
            if key not in overview:
                problems.append(f"概要：缺少欄位 {key}")
    if overview.get("repo") and not Path(overview["repo"]).is_absolute():
        problems.append("概要：repo 必須是絕對路徑")
    tables = {
        section: read_table(sections[section], section, problems) if section in sections else []
        for section in TABLES
    }
    return title or slug, overview, tables


def read_object(path):
    record = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(record, dict):
        raise ValueError("JSON 必須是物件")
    return record


def read_state(path, slug, problems):
    """Continuous-mode state written by team.py; absent outside continuous mode."""
    try:
        state = read_object(path)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError) as error:
        problems.append(f"state.json：{error}")
        return {}

    if state.get("slug") != slug:
        problems.append("state.json：slug 與目錄名稱不符")
    if not team_usage.valid_path_component(state.get("brain_sid")):
        problems.append("state.json：缺少有效的大腦 sid")
        state.pop("brain_sid", None)
    if not isinstance(state.get("status"), str) or not state["status"]:
        problems.append("state.json：缺少有效的 status")
        state.pop("status", None)
    for field in ("created_at", "deadline"):
        if field == "deadline" and field in state and state[field] is None:
            continue
        try:
            team_usage.parse_timestamp(state.get(field))
        except (OSError, ValueError, OverflowError):
            problems.append(f"state.json：缺少有效的 {field}")
            state.pop(field, None)
    return state


def clock(epoch):
    return datetime.fromtimestamp(epoch).astimezone().isoformat(timespec="seconds")


def job_rows(ledger, sid, now, stale_min):
    rows = []
    for record in ledger:
        if not record["job"]:
            continue
        row = record.copy()
        found = team_usage.subagent(sid, row["job"])
        if found is None:
            row["最後活動"] = "找不到 transcript"
        else:
            if found["status"] != "unknown":
                row["狀態"] = found["status"]
            last = found["last_activity"]
            row["最後活動"] = clock(last) if last is not None else ""
            stale = row["狀態"] == "running" and last is not None and now - last > stale_min * 60
            row["STALE"] = "STALE" if stale else ""
        rows.append(row)
    return rows


def git(repo, *args):
    try:
        root = Path(repo)
        if root.is_absolute() and root.is_dir():
            result = subprocess.run(
                ["git", "-C", repo, *args], check=True, capture_output=True, timeout=3,
                encoding="utf-8", errors="replace",
            )
            return result.stdout.strip()
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return ""


def add_line_details(rows, directory, repo, problems):
    for row in rows:
        line = row["線"]
        if LINE_NAMES.fullmatch(line):
            handoff = directory / f"{line}.md"
            try:
                status = read_keys(handoff.read_text(encoding="utf-8").splitlines()).get("狀態")
            except FileNotFoundError:
                status = None
            except (OSError, ValueError) as error:
                problems.append(f"{handoff.name}：{error}")
                status = None
            row["交接狀態"] = status
        else:
            problems.append(f"工作線：無效的線名 {line!r}")
        if repo and row["分支"] and not row["最新 commit"]:
            row["最新 commit"] = git(repo, "rev-parse", "--short", "--verify", "--end-of-options", row["分支"])


def display(value):
    return escape(str(value)) if value is not None and value != "" else "—"


CODE_COLUMNS = {"job", "最新 commit", "分支"}
PILL_KINDS = (
    ("fail", ("failed", "失敗", "cancelled", "已取消", "error", "🔴")),
    ("done", ("completed", "完成", "已答", "已關閉", "done", "✅", "已合入")),
    ("wait", ("等", "waiting", "queued", "unknown", "⚠", "待")),
    ("run", ("running", "進行中", "執行中", "▶")),
)


def pill(value):
    text = str(value)
    lowered = text.lower()
    kind = next((name for name, words in PILL_KINDS if any(word in lowered for word in words)), "idle")
    return f'<span class="pill {kind}">{escape(text)}</span>'


def cell(column, value):
    if value is None or value == "" or value == "—":
        return '<span class="muted">—</span>'
    if column == "狀態":
        return pill(value)
    if column in CODE_COLUMNS:
        return f"<code>{escape(str(value))}</code>"
    return escape(str(value))


def table(columns, rows):
    if not rows:
        return '<p class="empty">目前沒有項目</p>'
    header = "".join(f'<th scope="col">{escape(column)}</th>' for column in columns)
    body = []
    for row in rows:
        data = []
        for column in columns:
            value = row.get(column)
            attribute = ' class="stale"' if column == "STALE" and value == "STALE" else ""
            data.append(f"<td{attribute}>{display(value) if attribute else cell(column, value)}</td>")
        body.append("<tr>" + "".join(data) + "</tr>")
    return (
        f'<div class="scroll"><table><thead><tr>{header}</tr></thead><tbody>'
        + "".join(body) + "</tbody></table></div>"
    )


def section(title, content, *, urgent=False, span=""):
    classes = " ".join(name for name in ("urgent" if urgent else "", span) if name)
    attribute = f' class="{classes}"' if classes else ""
    return f"<section{attribute}><h2>{escape(title)}</h2>{content}</section>"


def stats(items):
    cards = "".join(
        f'<div class="stat {kind}"><div class="num">{escape(str(value))}</div><div class="label">{escape(label)}</div></div>'
        for label, value, kind in items
    )
    return f'<div class="stats">{cards}</div>'


def details(items):
    return "<dl>" + "".join(f"<dt>{escape(key)}</dt><dd>{display(value)}</dd>" for key, value in items) + "</dl>"


def measure_usage(sid, since):
    try:
        if not team_usage.valid_path_component(sid):
            raise ValueError("缺少有效的大腦 sid")
        total = team_usage.measure(sid, since=since)
        try:
            brain = team_usage.measure(sid, since=since, subagents=False)["weighted"]
        except FileNotFoundError:
            brain = 0
        return {**total, "brain": brain, "lines": total["weighted"] - brain}, None
    except (OSError, ValueError, OverflowError, RuntimeError) as error:
        return None, str(error)


def usage_section(usage, error, since):
    if usage is None:
        return f"<p>無法量測：{escape(error)}</p>"
    split = (
        ("大腦本身", team_usage.human_total(usage["brain"])),
        ("各線 subagent", team_usage.human_total(usage["lines"])),
        ("起算", since or "整個 session"),
    )
    raw = [(field, f"{usage[field]:,}") for field in team_usage.WEIGHTS_IN_TENTHS]
    note = '<p class="muted">換算：輸入 ×1、快取讀取 ×0.1、快取寫入 ×2、輸出 ×5，以 message id 去重。</p>'
    return f'<p class="weight">{display(usage["weighted_human"])}</p>' + details(split + tuple(raw)) + note


def document(title, header, sections, problems, summary=""):
    notice = ""
    if problems:
        items = "".join(f"<li>{escape(problem)}</li>" for problem in problems)
        notice = section("格式問題", f"<ul>{items}</ul>", urgent=True)
    content = "\n".join(sections)
    return f"""<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="30">
<title>{escape(title)}</title>
<style>
  :root {{ color-scheme: dark; --bg: #0d1117; --panel: #161b22; --panel2: #1c2230; --line: #2a3140;
    --text: #e6edf3; --muted: #8b949e; --accent: #7aa2f7; --red: #f7768e; --green: #9ece6a;
    --amber: #e0af68; --blue: #7dcfff; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0 auto; max-width: 80rem; padding: 1.75rem 1.5rem 3rem; background:
    radial-gradient(60rem 30rem at 10% -10%, #1a2340 0%, transparent 60%), var(--bg);
    color: var(--text); font: 14.5px/1.55 -apple-system, "SF Pro Text", "PingFang TC", system-ui, sans-serif;
    overflow-wrap: anywhere; min-height: 100vh; }}
  header {{ padding: 1.2rem 1.4rem 1rem; margin-bottom: 1rem; border: 1px solid var(--line);
    border-radius: 14px; background: linear-gradient(135deg, #1b2235, var(--panel)); }}
  .eyebrow {{ color: var(--accent); font-size: .72rem; letter-spacing: .14em; font-weight: 600; }}
  h1 {{ font-size: 1.7rem; margin: .2rem 0 .7rem; letter-spacing: -.01em; }}
  h2 {{ font-size: .82rem; margin: 0 0 .75rem; color: var(--muted); text-transform: uppercase;
    letter-spacing: .1em; font-weight: 650; }}
  p, dl, ul, pre {{ margin: .3rem 0 .5rem; }}
  dl {{ display: grid; grid-template-columns: max-content 1fr; gap: .2rem 1rem; }}
  dt {{ color: var(--muted); }}
  dd {{ margin: 0; }}
  .stats {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(9rem, 1fr)); gap: .75rem; margin-bottom: 1rem; }}
  .stat {{ padding: .8rem 1rem; border: 1px solid var(--line); border-radius: 12px; background: var(--panel); }}
  .stat .num {{ font-size: 1.6rem; font-weight: 700; font-variant-numeric: tabular-nums; }}
  .stat .label {{ color: var(--muted); font-size: .8rem; }}
  .stat.alert .num {{ color: var(--red); }} .stat.ok .num {{ color: var(--green); }}
  .stat.info .num {{ color: var(--blue); }} .stat.warn .num {{ color: var(--amber); }}
  main {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1rem; }}
  section {{ grid-column: 1 / -1; padding: 1rem 1.2rem; border: 1px solid var(--line);
    border-radius: 14px; background: var(--panel); }}
  section.half {{ grid-column: auto; }}
  .urgent {{ border-color: #5a2a35; border-left: 4px solid var(--red); background: linear-gradient(90deg, #2a1820, var(--panel) 40%); }}
  .urgent h2 {{ color: var(--red); }}
  .stale {{ color: var(--red); font-weight: 700; }}
  .weight {{ font-size: 2rem; font-weight: 750; color: var(--accent); font-variant-numeric: tabular-nums; }}
  .scroll {{ overflow-x: auto; }}
  table {{ width: 100%; border-collapse: collapse; font-size: .88rem; }}
  th, td {{ padding: .5rem .65rem; border-bottom: 1px solid var(--line); text-align: left; vertical-align: top; }}
  th {{ color: var(--muted); font-weight: 600; font-size: .76rem; letter-spacing: .04em; background: var(--panel2); }}
  tbody tr:hover {{ background: #1f2633; }}
  tbody tr:last-child td {{ border-bottom: 0; }}
  code, pre {{ font: 12.5px/1.5 "SF Mono", ui-monospace, Menlo, monospace; }}
  code {{ color: var(--blue); background: #0f1a2a; padding: .05rem .35rem; border-radius: 5px; }}
  pre {{ white-space: pre-wrap; color: #c0caf5; background: #0f141c; padding: .75rem .9rem; border-radius: 10px; border: 1px solid var(--line); }}
  .pill {{ display: inline-block; padding: .05rem .55rem; border-radius: 999px; font-size: .78rem; font-weight: 600;
    border: 1px solid transparent; white-space: nowrap; }}
  .pill.run {{ color: var(--blue); background: #12283a; border-color: #1f4561; }}
  .pill.done {{ color: var(--green); background: #18261a; border-color: #2d4a2f; }}
  .pill.wait {{ color: var(--amber); background: #2b2416; border-color: #4f4022; }}
  .pill.fail {{ color: var(--red); background: #2d171d; border-color: #5a2a35; }}
  .pill.idle {{ color: var(--muted); background: #1c212b; border-color: var(--line); }}
  .muted, .empty {{ color: var(--muted); }}
  .empty {{ font-style: italic; }}
  @media (max-width: 820px) {{ main {{ grid-template-columns: 1fr; }} section.half {{ grid-column: 1 / -1; }} }}
</style>
</head>
<body>
<header><div class="eyebrow">TEAM BOARD · 每 30 秒自動更新</div><h1>{escape(title)}</h1>{header}</header>
{summary}
{notice}
<main>
{content}
</main>
</body>
</html>
"""


def build_board(directory, slug, no_git, stale_min, now):
    generated = ("generated-at", now.isoformat(timespec="seconds"))
    try:
        source = (directory / "TEAM.md").read_text(encoding="utf-8")
    except OSError as error:
        problems = [f"TEAM.md：{error}"]
        return document(slug, details((("slug", slug), generated)), [], problems), problems, 2
    except UnicodeError:
        source = ""

    problems = [] if source else ["TEAM.md：內容為空或無法以 UTF-8 讀取"]
    title, overview, tables = parse_plan(source, slug, problems)
    state = read_state(directory / "state.json", slug, problems)
    sid = state.get("brain_sid") or overview.get("大腦 sid")
    if state.get("brain_sid") and overview.get("大腦 sid") and state["brain_sid"] != overview["大腦 sid"]:
        problems.append("概要：大腦 sid 與 state.json 不符")
    since = state.get("created_at")
    if since is None and overview.get("開始"):
        try:
            team_usage.parse_timestamp(overview["開始"])
            since = overview["開始"]
        except (OSError, ValueError, OverflowError):
            problems.append("概要：開始 必須是 ISO8601 時間")
    if state:
        deadline = state.get("deadline", "—")
        mode = ("持續模式", f"{state.get('status', '—')}｜截止 {'直到使用者停止' if deadline is None else deadline}")
    else:
        mode = ("持續模式", "未啟用")
    header = details((
        ("目標", overview.get("目標")), ("階段", overview.get("階段")), ("slug", slug), mode, generated,
    ))

    repo = None if no_git else overview.get("repo")
    add_line_details(tables["工作線"], directory, repo, problems)
    integration = overview.get("整合分支")
    recent = ""
    if repo and integration:
        recent = git(repo, "log", "--oneline", "-10", "--end-of-options", integration, "--")
    questions = [row for row in tables["等你決定"] if row["狀態"] not in ("已答", "已關閉")]
    requests = sorted(tables["交辦表"], key=lambda row: row["狀態"] in FINISHED_REQUESTS)
    jobs = job_rows(tables["Job 帳"], sid, now.timestamp(), stale_min)
    usage, usage_error = measure_usage(sid, since)
    stale = sum(job.get("STALE") == "STALE" for job in jobs)
    sections = [
        section("⚠ 等你決定", table(("Q", "摘要", "建議", "線"), questions), urgent=True),
        section("各線", table(("線", "目前工作", "最新 commit", "下一步", "狀態", "交接狀態"), tables["工作線"])),
        section("交辦 U", table(TABLES["交辦表"], requests)),
        section("Subagent", table((*TABLES["Job 帳"], "最後活動", "STALE"), jobs)),
        section("本輪換算用量（大腦＋各線 subagent）", usage_section(usage, usage_error, since)),
        section("最近 10 筆整合分支 commit", f"<pre>{escape(recent)}</pre>" if recent else '<p class="empty">無</p>'),
    ]
    active_jobs = [job for job in jobs if job.get("狀態") == "running"]
    open_requests = [row for row in requests if row["狀態"] not in FINISHED_REQUESTS]
    summary = stats((
        ("等你決定", len(questions), "alert" if questions else "ok"),
        ("工作線", len(tables["工作線"]), "info"),
        ("進行中 subagent", len(active_jobs), "info"),
        ("STALE", stale, "alert" if stale else "ok"),
        ("未完成 U", len(open_requests), "warn" if open_requests else "ok"),
        ("本輪用量", usage["weighted_human"] if usage else "—", "info"),
    ))
    return document(title, header, sections, problems, summary), problems, 0


def write_board(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    output = tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", errors="backslashreplace", dir=path.parent, prefix=".board-", delete=False,
    )
    temporary = Path(output.name)
    try:
        with output:
            output.write(content)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def nonnegative_number(value):
    number = float(value)
    if not 0 <= number < math.inf:
        raise argparse.ArgumentTypeError("expected a nonnegative, finite number")
    return number


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--team", required=True, metavar="SLUG")
    parser.add_argument("--out", type=Path, metavar="PATH")
    parser.add_argument("--watch", type=nonnegative_number, metavar="SECONDS")
    parser.add_argument("--no-git", action="store_true")
    parser.add_argument("--stale-min", type=nonnegative_number, default=15, metavar="MINUTES")
    args = parser.parse_args()
    if not team_usage.valid_path_component(args.team):
        parser.error("--team requires a valid team slug")
    if args.watch == 0:
        parser.error("--watch requires a positive interval")
    try:
        root = Path(os.environ.get("CLAUDE_TEAM_DIR") or "~/.claude/teams").expanduser()
        directory = root / args.team
        output = args.out.expanduser() if args.out else directory / "board.html"
        while True:
            now = datetime.now().astimezone()
            board, problems, code = build_board(directory, args.team, args.no_git, args.stale_min, now)
            write_board(output, board)
            for problem in problems:
                print(f"格式問題：{problem}", file=sys.stderr)
            if code or args.watch is None:
                return code
            time.sleep(args.watch)
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, OverflowError, RuntimeError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
