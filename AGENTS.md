# claude-plugins Agent Rules

## 定位

- 可散佈給他人的 Claude Code plugin marketplace（repo `claude-plugins`，marketplace 名稱 `ninja-plugins`）；每個 plugin 在 `plugins/<name>/`，由根目錄 `.claude-plugin/marketplace.json` 列出。
- 本 repo 擁有：marketplace manifest、各 plugin 的 manifest、skills、hooks、scripts、測試與 README。
- 不擁有：任何使用者個人的 AI 設定、外部派工工具或帳號規則；這些不得寫進本 repo。

## 硬規則

- 內容會給同事使用：不得出現個人路徑、email、個人帳號或額度池名稱、外部派工工具。
- 每個 plugin 自成一套，不依賴使用者的 `~/.claude/CLAUDE.md`，也不依賴其他 plugin。
- scripts 優先用 python3 標準函式庫；hook 必須 fail open（出錯或逾時都放行），對不相關的 session 不輸出任何東西。
- skill 與 README 用繁體中文；識別字、檔名、指令用英文。
- marketplace 名稱（`marketplace.json` 的 `name`）與 repo 名稱無關，不得含 `claude-plugins` 這類官方字樣（validate 會擋）；repo 名稱不受此限。
- 改版時 plugin 的 `plugin.json` 與 `marketplace.json` 對應項目的 `version` 同步。

## 驗證

- `claude plugin validate .`（marketplace）與 `claude plugin validate plugins/<name>`
- 各 plugin 的測試，例如 `python3 -m unittest discover -s plugins/team/tests`

## Git

- 依 `/ninja` root 規則：普通 `git commit`（不覆寫 author），不自動 push；push 與建立 remote 需使用者明確授權。
- commit 主旨 `<type>: <subject>`，body 條列，繁體中文；只動單一 plugin 時可在 subject 開頭寫 plugin 名消歧義。
