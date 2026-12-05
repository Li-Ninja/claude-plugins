# claude-team Agent Rules

## 定位

- 可散佈給他人的 Claude Code plugin：`/team` 大項目分流（大腦 + 子 session + 整合分支），只用 Claude。
- 本 repo 擁有：plugin manifest、`skills/team/SKILL.md` 流程、Stop hook 與 `scripts/team.py`、測試、README。
- 不擁有：任何使用者個人的 AI 設定、外部派工工具或帳號規則；這些不得寫進本 repo。

## 硬規則

- 內容會給同事使用：不得出現個人路徑、email、個人帳號或額度池名稱、外部派工工具。
- `skills/team/SKILL.md` 必須自成一套，不依賴使用者的 `~/.claude/CLAUDE.md`。
- `scripts/team.py` 只用 python3 標準函式庫；Stop hook 必須 fail open（出錯或逾時都放行），對沒有進行中團隊的 session 不輸出任何東西。
- skill 與 README 用繁體中文；識別字、檔名、指令用英文。
- 改版時 `plugin.json` 與 `marketplace.json` 的 `version` 同步。

## 驗證

- `python3 -m unittest discover -s tests`
- `claude plugin validate .`

## Git

- 依 `/ninja` root 規則：普通 `git commit`（不覆寫 author），不自動 push；push 與建立 remote 需使用者明確授權。
- commit 主旨 `<type>: <subject>`，body 條列，繁體中文。
