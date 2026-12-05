# PROJECT_STATE

> 更新時間：2026-12-05

## 現況

- 版本 `0.1.0`：`/team` skill、Stop hook、`scripts/team.py`（start / line / ask / status / team-check / stop / hook-stop）與 24 個單元測試。
- 狀態目錄 `~/.claude/teams/<slug>/`（`state.json`、`STOP`、`TEAM.md`、各線交接紀錄）；`.sessions/<sid>` 對應大腦 session 與團隊。可用 `CLAUDE_TEAM_DIR` 覆寫。
- 尚無 remote；建立與 push 需使用者授權。

## 已知限制

- 需要 Claude 桌面版 Code 分頁（`start_session`）。
- Windows 未驗證（無 `fcntl` 時不加鎖，hook 不設逾時鬧鐘）。

## 下一步

- 決定 remote（GitHub 公開或私有）後 push，README 補實際 URL。
- 在同事環境實測安裝與一輪 `/team`。
