# PROJECT_STATE

> 更新時間：2026-12-07

## 現況

- repo `claude-plugins`，marketplace 名稱 `ninja-plugins`；單一 plugin `ninja`（`plugins/ninja/`，安裝 `ninja@ninja-plugins`），所有 skill 放在裡面。
- `ninja` `0.4.0`，目前 skill：`/team`（撞名時用全名 `/ninja:team`）、Stop hook、`scripts/team.py`（start / until / line / ask / status / team-check / stop / hook-stop）、`scripts/worktree-audit.py`（audit / cleanup）與 46 個單元測試；skill 含交辦編號（U / Q）、`/team status`（含磁碟列）、封存已完成子 session、暫存 worktree 收尾、持續模式只做確認清單（待辦清單已確認／提案兩區）、effort 預設 high。上游同步至 god `3248bf3`、`4ed4036`、`55bdc79`、`f58b564`。狀態目錄 `~/.claude/teams/<slug>/`，可用 `CLAUDE_TEAM_DIR` 覆寫。
- 尚無 remote；建立與 push 需使用者授權。

## 已知限制

- `/team` 需要 Claude 桌面版 Code 分頁（`start_session`）；Windows 未驗證。

## 下一步

- 決定 remote（GitHub 公開或私有）後 push，README 補實際 URL。
- 在同事環境實測安裝與一輪 `/team`。
