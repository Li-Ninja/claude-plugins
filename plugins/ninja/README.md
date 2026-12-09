# ninja

Claude Code plugin，一次安裝取得下列所有 skill。平常直接打 `/<skill>`；只有你自己另有同名指令時，才用全名 `/ninja:<skill>`。

| Skill | 說明 |
| --- | --- |
| `/team` | 大項目分流：主 session 當「大腦」，把大項目拆成多條工作線，每條線由背景 subagent 在自己的 git worktree 實作，用本機看板（board.html）看全局，最後整合回一條整合分支。只用 Claude |

## 安裝

在 Claude Code 輸入：

```text
/plugin marketplace add https://github.com/Li-Ninja/claude-plugins.git
/plugin install ninja@ninja-plugins
```

安裝後重開 session 生效。更新：`/plugin marketplace update ninja-plugins`。移除：`/plugin uninstall ninja@ninja-plugins`。

# /team

## 需求

- Claude Code（桌面版 Code 分頁主要驗證；終端機版 `claude` 也有 Agent 工具，但未完整驗證）。
- `git`，目標專案是 git repo。
- `python3`（3.9 以上，只用標準函式庫）；看板、用量與持續模式的 Stop hook 需要它。主要在 macOS 驗證；Windows 未驗證。

## 使用

在指向目標 repo 的 session 輸入：

```text
/team 幫結帳流程加上優惠券；做到 18:00
```

如果你自己另有叫 `team` 的 skill 或指令，`/team` 會先對到那個；這時改打全名 `/ninja:team`。

流程：

1. **對焦**：大腦先讀 repo，只問查不到的事（目標、驗收、不做什麼）。
2. **拆法**：提出工作線（名稱、目標、驗收、檔案範圍、effort）、整合分支與待辦清單，等你確認。effort 預設 `high`（機械性的線 `medium`）；大腦建議用 `high`，`xhigh` 只在你指定時用。
3. **開工**：開整合分支，每條線開一個 worktree，由大腦派背景 subagent 在裡面實作（沿用大腦模型、effort 不高於大腦）。同一條線的下一批接續同一個 subagent。
4. **進行中**：主視窗每輪只寫一行（✅ / ⚠ / 🔴），全局看看板。subagent 不能直接問你，需要你決定的事會出現在看板「等你決定」與主視窗 ⚠，你回答大腦、大腦轉給那條線。
5. **整合**：大腦驗收各線（看 commit 與測試證據）、合回整合分支。**合回 main、push、production、DB 一律先問你。**

想要舊的「每條線一個子 session」（側欄可點進去直接對話，需要桌面版）：在 `/team` 時說「用子 session」。

## 看板

紀錄放在 `~/.claude/teams/<slug>/`：`TEAM.md`（總表）、各線交接紀錄與 `board.html`，不寫進你的 repo。

- 大腦每次更新 `TEAM.md` 都會重產 `board.html`；用瀏覽器打開 `file://<你的 HOME>/.claude/teams/<slug>/board.html`（桌面版可用 Browser pane），頁面每 30 秒自動重新整理。
- 想讓看板也跟著 subagent 即時狀態更新，在自己的終端機跑（大腦第一次開工時會給你完整指令）：

  ```bash
  python3 <plugin 路徑>/scripts/team-board.py --team <slug> --watch 30
  ```

- 內容：等你決定、各線、交辦 U、subagent（執行中／完成、最後活動、超過 15 分鐘沒動靜標 STALE）、本輪換算用量、整合分支最近 10 筆 commit；`TEAM.md` 格式有誤時頂端顯示紅色「格式問題」。
- 換算用量：輸入 ×1、快取讀取 ×0.1、快取寫入 ×2、輸出 ×5，以 message id 去重，分大腦本身與各線 subagent。單獨量：`python3 <plugin 路徑>/scripts/team-usage.py --sid <session id> [--since <ISO8601>] [--no-subagents] [--json]`。
- subagent 狀態讀自 Claude Code 本機 transcript（`~/.claude/projects/`，可用 `CLAUDE_PROJECTS_DIR` 覆寫）；這是未公開格式，讀不到時看板保留 `TEAM.md` 寫的狀態。

小技巧：

- 有事只要跟大腦說：補充、交辦、回答問題都在大腦講。你交代的每件事會編號（`U1`、`U2`…），完成要有證據才打勾。
- 隨時在任何 session 輸入 `/team status` 看看板路徑、一行摘要與等你決定的事（只讀）。
- 暫存 git worktree 用完就收：刪除前一定先問你，未合入的 commit、未提交變更與主目錄沒有的檔都會先保住。剩餘空間低於 20 GiB 時大腦會列出可刪清單請你決定。

## 持續模式

在參數帶截止（`做到 23:00`、`3h`、`直到停止`），或中途說「一直做到我喊停」。中途想改截止，直接說「截止改到 02:00」或「再做 2 小時」。之後 plugin 的 Stop hook 會：

- 有線在跑：讓大腦休息，等 subagent 完成通知再叫醒；某條線登記的 subagent 都結束時，指名那條線叫大腦驗收。
- 全部線結束：叫大腦開下一輪，只做你確認過的清單（未完成的交辦項目與對焦時列的待辦清單）。大腦發現的新工作（優化、補測試）只寫進 `TEAM.md` 的「提案」區，等你確認；清單做完就停止並回報完成項與提案。
- 自動結束：到截止、你喊停、達回合上限（300），或連續 3 輪 repo 沒變化；macOS 會發通知。

Stop hook 只對「有進行中團隊的大腦 session」生效，其他 session 一律直接放行。

## 暫存 worktree 與磁碟

```bash
python3 <plugin 路徑>/scripts/worktree-audit.py audit --repo <repo> [--team <slug>] [--json] [--min-free-gib 20]
python3 <plugin 路徑>/scripts/worktree-audit.py cleanup --repo <repo> [--confirm <worktree…>]
```

- `audit` 只讀：列出暫存 worktree 的判定（可刪 / 保留 / 可 prune）、所屬線、預估可釋放空間與剩餘空間。
- `cleanup` 不帶 `--confirm` 只印計畫；帶了才刪，且只刪判定為「可刪」的。刪前把主目錄沒有的檔複製回去，保留分支。
- repo 專屬設定放在該 repo 的 `.claude/worktree-audit.json`，例如只掃 `output/`：`{"scan_roots": ["output"], "exclude_globs": []}`。

## 停止

- 在大腦 session 說「停止」：大腦會結束持續模式，列出還在跑的 subagent，問你要不要停掉。
- 手動：`python3 <plugin 路徑>/scripts/team.py stop --team <slug>`。

# 開發

在 repo 根目錄執行：

```bash
python3 -m unittest discover -s plugins/ninja/tests
claude plugin validate plugins/ninja
```

結構（`plugins/ninja/` 底下）：

```text
.claude-plugin/plugin.json       plugin 資訊
skills/team/SKILL.md             /team 流程（單一大腦＋看板）
skills/team/sessions-mode.md     舊模式：每線一個子 session
hooks/hooks.json                 Stop hook（/team 持續模式）
scripts/team.py                  持續模式狀態與 hook（工作線綁 subagent）
scripts/team-board.py            看板 board.html（--watch）
scripts/team-usage.py            transcript 換算用量與 subagent 狀態
scripts/worktree-audit.py        暫存 worktree 盤點與收尾
tests/                           各腳本測試與 testdata/
```
