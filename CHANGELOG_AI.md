# CHANGELOG_AI

## 2026-12-07

### /team 持續模式只做確認清單、effort 預設 high

- 移植上游 `f58b564` 的兩項：持續模式下一輪只取未完成 `U…` 與 `TEAM.md`「待辦清單」已確認區，新發現的工作寫進「提案」區不自己開工，沒有可做項時 `team.py stop --done` 並回報完成項與提案；對焦時列待辦清單，`TEAM.md` 加「待辦清單」（已確認、提案兩區）。
- effort：線預設 `high`、機械性 `medium`、不高於大腦；大腦建議 `high`，`xhigh` 只在使用者指定時用。
- 不移植：Claude 池分流與任何額度池內容。`team.py` 已有 `stop --done`，hook 文字中性，程式未改。
- README 同步；版本 0.3.0 → 0.4.0。

### /team 暫存 worktree 盤點與收尾

- 移植上游 `55bdc79`：新增 `scripts/worktree-audit.py`（`audit` 只讀、`cleanup --confirm` 經使用者同意才刪，刪前把主目錄沒有的檔複製回去、保留分支）與 16 個測試（30 → 46）。
- 不移植：Codex companion、claude-pool 與 `goal.py jobs` 的 job 檢查；保留程序 cwd 檢查。團隊目錄改讀 `CLAUDE_TEAM_DIR`（與 `team.py` 一致）。
- SKILL：工具變數 `W`、brief 收尾規則、封存前盤點、每次被叫醒盤點與低空間 🔴、`/team status` 磁碟列與低空間待決項、新增「暫存 worktree 與磁碟」小節（含 `.claude/worktree-audit.json` 範例）。
- README 補用法；版本 0.2.0 → 0.3.0。

### /team 同步上游：交辦編號、/team status、封存、until

- 移植上游 `3248bf3`：使用者只需對大腦說話、`Q` / `U` 編號與交辦表、派工判斷（獨立工作開新子 session、檔案重疊排隊、自動輪次被拒改提案卡）、封存已完成子 session、進度表白話「大腦｜…」第一列與溢出順序、主視窗整輪一行、新增 `/team status`。「大腦自己派的外部工作」改為大腦自己的 subagent／背景工作。
- 封存授權改寫為「使用 `/team` 即同意封存本團隊開出的子 session」（上游是使用者個人的長期授權）；README 補說明。
- 移植上游 `4ed4036`：`team.py until <spec>` 只改截止、不動各線；日期時間須為未來；只限團隊的大腦 session。新增 6 個測試（24 → 30）。
- 版本 0.1.0 → 0.2.0。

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
