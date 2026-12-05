# CHANGELOG_AI

## 2026-12-05

### 記錄 /team 的上游同步規則

- `AGENTS.md` 新增「上游同步（`/team`）」：`plugins/ninja` 的 `/team` 是使用者個人版（god repo）的對外移植，上游修改時手動移植適用部分；只寫在內部文件，不出現在 README 與 `SKILL.md`。

### plugin 改為單一工具組 ninja

- `plugins/team` 改名 `plugins/ninja`，plugin 名 `ninja`（安裝 `ninja@ninja-plugins`，全名 `/ninja:team`，平常打 `/team`）；之後的 skill 都加在同一個 plugin。
- README、AGENTS、PROJECT_STATE 改為單一 plugin 結構，補「新增 skill」步驟與 hook 範圍限制。

### 補上 remote 與使用說明

- 設定 `origin` 為 GitHub `Li-Ninja/claude-plugins`，README 的 marketplace add 指令改為實際 URL。
- `team` README 改以 `/team` 為主要用法，只在使用者自己另有 `team` 指令時才用全名 `/team:team`。

### 改為多 plugin marketplace

- repo 由 `claude-team` 改名 `claude-plugins`，作為多 plugin 的 marketplace（marketplace 名稱 `ninja-plugins`）；原 plugin 移到 `plugins/team/`，plugin 名改為 `team`（指令 `/team:team`，安裝 `team@ninja-plugins`）。
- 新增根目錄 README（plugin 清單、新增 plugin 步驟）；AGENTS / PROJECT_STATE 改寫為 marketplace 層級。
- marketplace 名稱不用 `claude-plugins`：validate 判定冒充官方；repo 名稱不受影響。

### 建立 claude-team plugin

- 新增 `/team` skill（對焦 → 拆法 → 整合分支 → 每線一個子 session → 交接紀錄 → 整合；主視窗只看進度表；可選持續模式），只用 Claude，子 session 自行實作並以 subagent 做平行工作與第二意見。
- 新增 Stop hook 與 `scripts/team.py`（python3 標準函式庫），只對有進行中團隊的大腦 session 生效，出錯 fail open。
- 新增 plugin / marketplace manifest、README 與 `tests/test_team.py`。
