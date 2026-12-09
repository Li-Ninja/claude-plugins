# PROJECT_STATE

> 更新時間：2026-12-10

## 現況

- repo `claude-plugins`，marketplace 名稱 `ninja-plugins`；單一 plugin `ninja`（`plugins/ninja/`，安裝 `ninja@ninja-plugins`），所有 skill 放在裡面。
- `ninja` `0.5.0`，目前 skill：`/team`（撞名時用全名 `/ninja:team`）。預設「單一大腦＋看板」：各線是大腦派的背景 subagent（同線用 `SendMessage` 接續），`TEAM.md` 結構化格式；舊的每線一個子 session 模式移到 `skills/team/sessions-mode.md`，只在使用者明說時用。腳本：`team.py`（start / until / line〔`--job`／`--add-job` 綁 subagent〕/ ask / status / team-check / stop / hook-stop）、`team-board.py`（board.html、`--watch`、格式問題紅條）、`team-usage.py`（換算用量、subagent 狀態）、`worktree-audit.py`；63 個單元測試。上游同步至 god `046203b`、`6543d03`、`96ab966`。狀態目錄 `~/.claude/teams/<slug>/`（`CLAUDE_TEAM_DIR`），transcript 目錄可用 `CLAUDE_PROJECTS_DIR` 覆寫。
- 尚無 remote；建立與 push 需使用者授權。

## 已知限制

- subagent 狀態讀 Claude Code 本機 transcript 的 `agent-<id>.meta.json`（未公開格式，讀不到時視為仍在跑）。
- 終端機版 `claude` 與 Windows 未驗證；舊子 session 模式需要桌面版。

## 下一步

- 決定 remote（GitHub 公開或私有）後 push，README 補實際 URL。
- 在同事環境實測安裝與一輪 `/team`。
