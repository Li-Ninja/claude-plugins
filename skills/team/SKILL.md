---
name: team
description: 大項目分流：主 session 當大腦，和使用者對焦整體後拆成多條工作線，每條線開一個子 session 在獨立 worktree 實作，再整合回一條整合分支。只在使用者輸入 /team 時使用。
argument-hint: "[大概方向]；[做到 <HH:MM|3h|直到停止>]（可省略）"
disable-model-invocation: true
---

# /team — 大項目分流

使用者輸入：$ARGUMENTS

本檔自成一套，不依賴使用者其他設定。只用 Claude：實作由各子 session 自己做，需要平行或第二意見時用 subagent（Agent 工具），不派外部工具或其他帳號。

狀態工具（python3 標準函式庫）：

```bash
T="${CLAUDE_PLUGIN_ROOT}/scripts/team.py"
```

若上面的變數沒有被展開成實際路徑，改用本 skill 目錄往上兩層的 `scripts/team.py`。第一次用時把展開後的**絕對路徑**記進 `TEAM.md`，給子 session 的 brief 也一律寫絕對路徑（子 session 沒有這個變數）。

## 0. 術語與角色

- **大腦**：使用者下 `/team` 的這個主 session。負責讀現況、和使用者對焦、提出拆法、開子 session、整合與最終驗收；**不親自做各線實作**。
- **子 session**：用 `start_session` 開出、掛在側欄、使用者能點進去對話的 session，每條工作線一個，只開一層。
- **subagent**：Agent 工具開的背景工作，結果只交回呼叫它的 session。子 session 用它做平行工作、獨立 review 或第二意見。
- **整合分支**：大腦從 base 開的分支，各線從它開自己的 worktree 與分支，完成後由大腦合回。
- **團隊目錄**：`~/.claude/teams/<slug>/`，放 `TEAM.md`、各線交接紀錄與持續模式狀態；不寫進目標 repo。slug 用整合分支名把 `/` 換成 `-`（只能英數、`.`、`_`、`-`，英數開頭）。

## 1. 對焦整體（大腦）

1. 先讀目標 repo 的 `AGENTS.md` / `CLAUDE.md`、README、狀態文件、相關 source 與 `git status`；查得到的不問。目標 repo 的規則（分支、commit、測試、push）優先於本檔預設。
2. 用 `mcp__ccd_session_mgmt__get_session`（`session_id: "self"`）取得大腦目前的模型與 effort。不讀環境變數（那是 session 開啟時的值，使用者之後在選單調整不會更新）。子 session 會沿用大腦模型；effort 是各線上限。
3. 確認可用 `start_session`（Claude 桌面版 Code 分頁才有）。不能用就停下告訴使用者：此流程需要桌面版。
4. 只問查不到又會改變方向的事，用一張問答卡一次問完：這次要做到什麼、怎樣算完成（驗收）、哪些不做。
5. 提出拆法，用一張問答卡請使用者確認或修改：
   - 每條工作線：名稱（小寫英數與連字號，最多 40 字）、目標、驗收、負責的檔案範圍、effort
   - 整合分支名稱（附建議，例如 `team/<主題>`）
   - 共用檔案（介面、型別、設定）指定由哪一條線負責；有依賴的線寫明先後
   - effort 依該線難度決定，不高於大腦自己的等級
   - 平行的線不可改同一批檔案

使用者確認拆法前，不開分支、不開子 session。

## 2. 開工

1. 從目標 repo 的 base（預設 `main` 目前的 commit）開整合分支，記下 base SHA。
2. 建立團隊目錄並寫 `TEAM.md`：
   - 狀態（進行中 / 已結束）、大腦 session ID（`SendMessage` 用 `$CLAUDE_CODE_HOST_SESSION_ID` 的 `local_…`；`team.py` 用 `$CLAUDE_CODE_SESSION_ID`）、`team.py` 絕對路徑
   - 目標、驗收、不做什麼、base SHA、整合分支
   - 工作線表：名稱、子 session 連結、分支、檔案範圍、effort、依賴、狀態
   - 跨線決策
3. 每條沒有前置依賴的線用 `start_session` 開子 session：
   - `initiation: "user_asked"`（使用者已透過 /team 與確認拆法明確要求）
   - `context: "fresh"`、`use_worktree: true`、`source_branch: <整合分支>`、`branch_name: <本線分支>`
   - 不指定 `model`（沿用大腦）、`effort` 依拆法
   - `prompt` 放 brief、`background` 放整體目標與拆法摘要（至少 80 字元）
   - 有依賴的線，等前置線驗收並合入整合分支後再開，記錄當時的整合分支 SHA
4. brief 必含（見下方「子 session brief 範本」）。
5. 把進度表建成任務清單（見第 4 節），並向使用者回報一次：整合分支、各線子 session 連結。

### 子 session brief 範本

brief 用英文寫，業務名詞保留原文：

```text
[Team line brief]
Overall goal: <one sentence>
This line: <name> — goal: <…>; acceptance: <…>
Owned files: <paths>. Everything else is read-only for you.
Repo: <path>; integration branch: <branch>; your branch: <branch>; base SHA: <sha>. Work only in your worktree.
You may decide: reversible implementation details inside your scope.
Ask the user in this session: trade-offs that change this line's goal or acceptance.
Report to the brain (SendMessage to <local_… brain id>, one item at a time, with a recommended answer):
  touching another line's files, cross-line interface changes, push / production / DB / public contract.
Do the implementation yourself. Use subagents (Agent tool) for parallel independent pieces or an
independent read-only review / second opinion (e.g. security, data, public interface). Do not start
further sessions. Follow the repo's own AGENTS.md / CLAUDE.md for tests and commits; commit only to
your branch, never push, never merge into main.
Handoff record: create ~/.claude/teams/<slug>/<line>.md in your FIRST turn and keep it current:
  branch, commit SHAs, tests run + results, important decisions, open issues.
Reporting: every wrap-up recap and final message must be short and START with a status symbol
  (✅ done / ⚠ needs decision / 🔴 blocked / 進行中) followed by the handoff record path.
  Details go only in the handoff record.
[Continuous mode only] Before starting each new piece of work run:
  python3 <absolute path to team.py> team-check --team <slug>
  Non-zero exit = team stopped or past deadline: start nothing new, wrap up or list in-flight work,
  update the handoff record, then report to the brain.
```

## 3. 持續模式（可選）

使用者在 `/team` 參數帶截止（`做到 23:00`、`3h`、`直到停止`），或中途說「持續到 …」「一直做到我喊停」時啟用。啟用後由 plugin 的 Stop hook 推動：有線在跑時讓大腦休息等子 session 通知；全部結束時叫大腦規劃下一輪；截止、使用者停止、達回合上限（預設 300）或連續 3 輪 repo 沒變化時自動結束（macOS 會發通知）。

1. 啟用：

   ```bash
   python3 "$T" start --team <slug> --goal "<整體目標>" --done "<驗收>" --until "<截止>" --repo "<repo>"
   ```

   `--until` 用 `HH:MM`、`YYYY-MM-DD HH:MM`、`3h`、`90m`；「直到停止」用 `stop`。slug 已用過（之前停止過又要重啟）時，先確認沒有線還在跑，再加 `--force`。
   - 開工前就給了截止：先啟用，再開子 session。
   - 中途啟用：對每條還在進行的線跑 `line <線名> running`（或 `waiting-user`），並用 `SendMessage` 通知該子 session 從現在起開新工作前跑 `team-check`。
2. 線狀態：`python3 "$T" line <線名> running|waiting-user|done|cancelled`。`start_session` 成功後才標 `running`。每次被子 session 通知叫醒時，用 `mcp__ccd_session_mgmt__list_sessions`（`linked: true`）核對各線狀態並更新。
3. 下一輪：沿用同一個 slug、整合分支與已確認的大方向與驗收（不重跑對焦），規劃優化、補測試、修 review 發現的問題，直接開新線，不逐一和使用者核對；決策記在 `TEAM.md`。只有改方向或驗收、合回 main、push、production / DB 才找使用者，提問前先跑 `python3 "$T" ask`（讓 Stop hook 放行一次）。
4. 使用者說「停止」「停」或同義說法：立刻跑 `python3 "$T" stop`（各線的 `team-check` 會跟著回非 0），向使用者總結並列出仍在跑的線，問要不要停掉。確定已無值得做的事時跑 `python3 "$T" stop --done`。
5. 查狀態：`python3 "$T" status`。

## 4. 主視窗＝進度表

使用者在大腦主視窗只看進度表，細節點進子 session 或看 `TEAM.md`。

- 進度表就是大腦的任務清單（`update_plan`）。每次整份重送 `items`，1–12 列：
  - 第一列是唯一的 `in_progress`「協調」列
  - 其餘每條線一列，實際狀態寫在列文字（例如「前端｜等你決定｜登入頁欄位」），完成的線標 `completed`，其他標 `pending`
  - 線超過 11 條時合併成組，完整清單在 `TEAM.md`
- 每次被叫醒：先核對各線狀態，處理可合併的線與可開的依賴線，狀態有變才重送進度表一次，新連結與測試結果記進 `TEAM.md`。
- 每輪結尾只寫一句話（例如「進度表已更新」）。只有三類多寫，同一件事只講一次：
  - ✅ 已驗收的里程碑：一行，附 commit
  - ⚠ 等你決定：附子 session 連結與建議答案
  - 🔴 重大風險
- 對焦、拆法提案與最終報告照各自格式，不受一句話限制。
- 不寫進行中自述（「正在…，接著…」）；wrap_up 需要時只寫一句指向 `TEAM.md`。
- 大腦自己的 Bash 一律短、前景執行；全量測試、合併後驗證、長時間建置交給負責的線或 subagent，大腦只依合併後 SHA 核對證據。

## 5. 整合

1. 子 session 完成時，讀它的交接紀錄並驗收（看 commit 與測試證據，不只看回報）；依依賴順序合回整合分支，跑跨線驗收。合到整合分支不用問使用者。
2. 衝突或跨線驗收失敗：判斷歸屬後，用 `SendMessage` 交回負責的子 session 修。
3. 全部完成後，向使用者報告整體結果（做了什麼、驗收結果、風險、未驗證項目），並詢問是否合回 main。**合回 main、push、production、DB 一律先問使用者**；持續模式中也一樣。

## 6. 進行中

- context 壓縮或續接後，先重讀 `TEAM.md` 與各線交接紀錄再繼續。
- 使用者要開新的大階段時，同一個主 session 可以再跑一次 `/team`（新的 slug、重新對焦）；上一輪的 `TEAM.md` 狀態標為已結束。持續模式內的自動輪次不算新階段，沿用原 slug。
