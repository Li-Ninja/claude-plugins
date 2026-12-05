# CHANGELOG_AI

## 2026-12-05

### 建立 claude-team plugin

- 新增 `/team` skill（對焦 → 拆法 → 整合分支 → 每線一個子 session → 交接紀錄 → 整合；主視窗只看進度表；可選持續模式），只用 Claude，子 session 自行實作並以 subagent 做平行工作與第二意見。
- 新增 Stop hook 與 `scripts/team.py`（python3 標準函式庫），只對有進行中團隊的大腦 session 生效，出錯 fail open。
- 新增 plugin / marketplace manifest、README 與 `tests/test_team.py`。
