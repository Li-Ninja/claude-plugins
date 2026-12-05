# claude-plugins Agent Rules

## 定位

- 可散佈給他人的 Claude Code plugin marketplace（repo `claude-plugins`，marketplace 名稱 `ninja-plugins`）。所有 skill 放在單一 plugin `plugins/ninja/`（使用者裝一次取得全部），由根目錄 `.claude-plugin/marketplace.json` 列出。
- 本 repo 擁有：marketplace manifest、各 plugin 的 manifest、skills、hooks、scripts、測試與 README。
- 不擁有：任何使用者個人的 AI 設定、外部派工工具或帳號規則；這些不得寫進本 repo。

## 硬規則

- 內容會給同事使用：不得出現個人路徑、email、個人帳號或額度池名稱、外部派工工具。
- 每個 skill 自成一套，不依賴使用者的 `~/.claude/CLAUDE.md`。
- 新 skill 加在 `plugins/ninja/skills/<name>/`，不另開 plugin（除非使用者決定）；hook 會套用到所有安裝者，必須只對用到該 skill 的 session 生效。
- scripts 優先用 python3 標準函式庫；hook 必須 fail open（出錯或逾時都放行），對不相關的 session 不輸出任何東西。
- skill 與 README 用繁體中文；識別字、檔名、指令用英文。
- marketplace 名稱（`marketplace.json` 的 `name`）與 repo 名稱無關，不得含 `claude-plugins` 這類官方字樣（validate 會擋）；repo 名稱不受此限。
- 改版時 `plugins/ninja/.claude-plugin/plugin.json` 與 `marketplace.json` 的 `version` 同步。

## 上游同步（`/team`）

- `plugins/ninja` 的 `/team` 是使用者個人版的對外移植：只用 Claude，拿掉額度池、Codex 與個人路徑。
- 上游在使用者的 god repo：`agents/claude/skills/team/`（流程）、`agents/claude/CLAUDE.md` 的「大項目分流」一節（共通規則與主視窗規則），以及 `agents/claude/hooks/goal.py` 的團隊功能（`start --team`、`line`、`team-check`、`ask`、`stop`、`status`、`hook-stop`）。
- 同步是手動的：上游有實質修改時，由使用者開本 repo 的 session，只移植適用部分；不自動同步，也不整份覆蓋。
- 本節只寫在 repo 內部文件；README、`SKILL.md` 等給使用者看的檔案不得提到 god。

## 驗證

- `claude plugin validate .`（marketplace）與 `claude plugin validate plugins/ninja`
- 各 plugin 的測試，例如 `python3 -m unittest discover -s plugins/ninja/tests`

## Git

- 依 `/ninja` root 規則：普通 `git commit`（不覆寫 author），不自動 push；push 與建立 remote 需使用者明確授權。
- commit 主旨 `<type>: <subject>`，body 條列，繁體中文；只動單一 skill 時可在 subject 開頭寫 skill 名消歧義。
