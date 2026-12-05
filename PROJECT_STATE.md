# PROJECT_STATE

> 更新時間：2026-12-05

## 現況

- repo `claude-plugins`，marketplace 名稱 `ninja-plugins`；單一 plugin `ninja`（`plugins/ninja/`，安裝 `ninja@ninja-plugins`），所有 skill 放在裡面。
- `ninja` `0.1.0`，目前 skill：`/team`（撞名時用全名 `/ninja:team`）、Stop hook、`scripts/team.py`（start / line / ask / status / team-check / stop / hook-stop）與 24 個單元測試。狀態目錄 `~/.claude/teams/<slug>/`，可用 `CLAUDE_TEAM_DIR` 覆寫。
- 尚無 remote；建立與 push 需使用者授權。

## 已知限制

- `/team` 需要 Claude 桌面版 Code 分頁（`start_session`）；Windows 未驗證。

## 下一步

- 決定 remote（GitHub 公開或私有）後 push，README 補實際 URL。
- 在同事環境實測安裝與一輪 `/team`。
