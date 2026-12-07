# ninja

Claude Code plugin，一次安裝取得下列所有 skill。平常直接打 `/<skill>`；只有你自己另有同名指令時，才用全名 `/ninja:<skill>`。

| Skill | 說明 |
| --- | --- |
| `/team` | 大項目分流：主 session 當「大腦」，把大項目拆成多條工作線，每條線開一個子 session 在自己的 git worktree 實作，最後整合回一條整合分支。只用 Claude |

## 安裝

在 Claude Code 輸入：

```text
/plugin marketplace add https://github.com/Li-Ninja/claude-plugins.git
/plugin install ninja@ninja-plugins
```

安裝後重開 session 生效。更新：`/plugin marketplace update ninja-plugins`。移除：`/plugin uninstall ninja@ninja-plugins`。

# /team

## 需求

- **Claude 桌面版（Code 分頁）**：子 session（`start_session`）、側欄與進度表是桌面版的功能，終端機版 `claude` 無法使用此流程。
- `git`，目標專案是 git repo。
- `python3`（3.9 以上，只用標準函式庫）；持續模式的 Stop hook 需要它。主要在 macOS 驗證；Windows 未驗證。

## 使用

在桌面版開一個指向目標 repo 的 session，輸入：

```text
/team 幫結帳流程加上優惠券；做到 18:00
```

如果你自己另有叫 `team` 的 skill 或指令，`/team` 會先對到那個；這時改打全名 `/ninja:team`。

流程：

1. **對焦**：大腦先讀 repo，只問查不到的事（目標、驗收、不做什麼）。
2. **拆法**：提出工作線（名稱、目標、驗收、檔案範圍、effort）、整合分支與待辦清單，等你確認。effort 預設 `high`（機械性的線 `medium`）；大腦建議用 `high`，`xhigh` 只在你指定時用。
3. **開工**：開整合分支，每條線開一個子 session（獨立 worktree、沿用大腦模型、effort 不高於大腦）。
4. **進行中**：主視窗只顯示進度表；只有 ✅ 里程碑、⚠ 等你決定、🔴 重大風險會多寫。線內問題在子 session 裡問你，點側欄進去回答。
5. **整合**：大腦驗收各線交接紀錄、合回整合分支，並封存已完成的子 session（只封存不刪除，可在側欄取消封存）。**合回 main、push、production、DB 一律先問你。**

小技巧：

- 有事只要跟大腦說：補充、交辦、回答子 session 的問題都可以在大腦講，它會轉給負責的線。你交代的每件事會編號（`U1`、`U2`…），完成要有證據才打勾。
- 隨時在任何 session 輸入 `/team status` 看整體進度與磁碟剩餘空間（只讀）。
- 各線在 scratchpad 另開的暫存 git worktree 用完就收：刪除前一定先問你，未合入的 commit、未提交變更與主目錄沒有的檔都會先保住。剩餘空間低於 20 GiB 時大腦會列出可刪清單請你決定。

紀錄放在 `~/.claude/teams/<slug>/`：`TEAM.md`（總表）與各線交接紀錄，不寫進你的 repo。

## 持續模式

在參數帶截止（`做到 23:00`、`3h`、`直到停止`），或中途說「一直做到我喊停」。中途想改截止，直接說「截止改到 02:00」或「再做 2 小時」。之後 plugin 的 Stop hook 會：

- 有線在跑：讓大腦休息，等子 session 回報再叫醒。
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

- 在大腦 session 說「停止」：大腦會結束持續模式，列出還在跑的線，問你要不要停掉。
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
skills/team/SKILL.md             /team 流程
hooks/hooks.json                 Stop hook（/team 持續模式）
scripts/team.py                  持續模式狀態與 hook
scripts/worktree-audit.py        暫存 worktree 盤點與收尾
tests/test_team.py               team.py 測試
tests/test_worktree_audit.py     worktree-audit.py 測試
```
