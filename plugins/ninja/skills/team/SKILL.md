---
name: team
description: 大項目分流：主 session 當大腦，和使用者對焦整體後拆成多條工作線，每條線開一個子 session 在獨立 worktree 實作，再整合回一條整合分支。只在使用者輸入 /team 時使用。
argument-hint: "[大概方向]；[做到 <HH:MM|3h|直到停止>]（可省略）  |  status [slug]"
disable-model-invocation: true
---

# /team — 大項目分流

使用者輸入：$ARGUMENTS

參數是 `status`（可帶 slug）時只做第 8 節「查看進度」，不往下走。

本檔自成一套，不依賴使用者其他設定。只用 Claude：實作由各子 session 自己做，需要平行或第二意見時用 subagent（Agent 工具），不派外部工具或其他帳號。

狀態與盤點工具（python3 標準函式庫）：

```bash
T="${CLAUDE_PLUGIN_ROOT}/scripts/team.py"            # 持續模式狀態
W="${CLAUDE_PLUGIN_ROOT}/scripts/worktree-audit.py"  # 暫存 worktree 盤點與收尾（第 6 節）
```

若上面的變數沒有被展開成實際路徑，改用本 skill 目錄往上兩層的 `scripts/`。第一次用時把展開後的**絕對路徑**記進 `TEAM.md`，給子 session 的 brief 也一律寫絕對路徑（子 session 沒有這個變數）。

## 0. 術語與角色

- **大腦**：使用者下 `/team` 的這個主 session。負責讀現況、和使用者對焦、提出拆法、開子 session、整合與最終驗收；**不親自做各線實作**。
- **子 session**：用 `start_session` 開出、掛在側欄、使用者能點進去對話的 session，每條工作線一個，只開一層。effort 預設 `high`，機械性的線用 `medium`，不高於大腦；大腦本身建議 `high`，`xhigh` 只在使用者指定時用。
- **subagent**：Agent 工具開的背景工作，結果只交回呼叫它的 session。子 session 用它做平行工作、獨立 review 或第二意見。
- **整合分支**：大腦從 base 開的分支，各線從它開自己的 worktree 與分支，完成後由大腦合回。
- **交辦項目**：使用者在大腦交代的每一件事，編號 `U1`、`U2`…；子 session 等使用者回答的問題編號 `Q1`、`Q2`…。
- **團隊目錄**：`~/.claude/teams/<slug>/`，放 `TEAM.md`、各線交接紀錄與持續模式狀態；不寫進目標 repo。slug 用整合分支名把 `/` 換成 `-`（只能英數、`.`、`_`、`-`，英數開頭）。

## 1. 對焦整體（大腦）

1. 先讀目標 repo 的 `AGENTS.md` / `CLAUDE.md`、README、狀態文件、相關 source 與 `git status`；查得到的不問。目標 repo 的規則（分支、commit、測試、push）優先於本檔預設。
2. 用 `mcp__ccd_session_mgmt__get_session`（`session_id: "self"`）取得大腦目前的模型與 effort。不讀環境變數（那是 session 開啟時的值，使用者之後在選單調整不會更新）。子 session 會沿用大腦模型；effort 是各線上限。大腦是 `xhigh` 而使用者沒指定時，建議改成 `high`（省額度）。
3. 確認可用 `start_session`（Claude 桌面版 Code 分頁才有）。不能用就停下告訴使用者：此流程需要桌面版。
4. 只問查不到又會改變方向的事，用一張問答卡一次問完：這次要做到什麼、怎樣算完成（驗收）、哪些不做。
5. 提出拆法，用一張問答卡請使用者確認或修改：
   - 每條工作線：名稱（小寫英數與連字號，最多 40 字）、目標、驗收、負責的檔案範圍、effort
   - 整合分支名稱（附建議，例如 `team/<主題>`）
   - 共用檔案（介面、型別、設定）指定由哪一條線負責；有依賴的線寫明先後
   - effort 預設 `high`，機械性的線 `medium`，不高於大腦自己的等級
   - 待辦清單：本次要做的事（使用者原話整理），寫進 `TEAM.md`；持續模式只從這份清單與 `U…` 取工作
   - 平行的線不可改同一批檔案

使用者確認拆法前，不開分支、不開子 session。

## 2. 開工

1. 從目標 repo 的 base（預設 `main` 目前的 commit）開整合分支，記下 base SHA。
2. 建立團隊目錄並寫 `TEAM.md`：
   - 狀態（進行中 / 已結束）、大腦 session ID（`SendMessage` 用 `$CLAUDE_CODE_HOST_SESSION_ID` 的 `local_…`；`team.py` 用 `$CLAUDE_CODE_SESSION_ID`）、`team.py` 與 `worktree-audit.py` 絕對路徑
   - 目標、驗收、不做什麼、base SHA、整合分支
   - 工作線表：名稱、子 session id 與連結、分支、檔案範圍、effort、依賴、狀態
   - 交辦表：編號、內容、負責的線、狀態、證據
   - 待辦清單：已確認、提案兩區
   - 跨線決策
3. 每條沒有前置依賴的線用 `start_session` 開子 session：
   - `initiation: "user_asked"`（使用者已透過 /team 與確認拆法明確要求）
   - `context: "fresh"`、`use_worktree: true`、`source_branch: <整合分支>`、`branch_name: <本線分支>`
   - 不指定 `model`（沿用大腦）、`effort` 依拆法
   - `prompt` 放 brief、`background` 放整體目標與拆法摘要（至少 80 字元）
   - 有依賴的線，等前置線驗收並合入整合分支後再開，記錄當時的整合分支 SHA
4. brief 必含（見下方「子 session brief 範本」）。
5. 把進度表建成任務清單（見第 5 節），並向使用者回報一次：整合分支、各線子 session 連結。

### 子 session brief 範本

brief 用英文寫，業務名詞保留原文：

```text
[Team line brief]
Overall goal: <one sentence>
This line: <name> — goal: <…>; acceptance: <…>
Owned files: <paths>. Everything else is read-only for you.
Repo: <path>; integration branch: <branch>; your branch: <branch>; base SHA: <sha>. Work only in your worktree.
You may decide: reversible implementation details inside your scope.
Ask the user in this session: trade-offs that change this line's goal or acceptance. Number each
  question (Q1, Q2…). When you ask, also SendMessage the brain one line: "⚠ waiting for user: Q<n> <summary>".
  The user may answer in the brain instead; the brain forwards it. Confirm receipt to the brain.
Report to the brain (SendMessage to <local_… brain id>, one item at a time, with a recommended answer):
  touching another line's files, cross-line interface changes, push / production / DB / public contract.
Assigned user items: <U… numbers> — record the evidence for each in the handoff record when done.
Decide on your own anything that does not need the user or another line; write it in the handoff
record instead of messaging the brain.
Do the implementation yourself. Use subagents (Agent tool) for parallel independent pieces or an
independent read-only review / second opinion (e.g. security, data, public interface). Do not start
further sessions. Follow the repo's own AGENTS.md / CLAUDE.md for tests and commits; commit only to
your branch, never push, never merge into main.
Handoff record: create ~/.claude/teams/<slug>/<line>.md in your FIRST turn and keep it current:
  branch, commit SHAs, tests run + results, important decisions, open issues.
Temporary worktrees: any extra git worktree you create in your scratchpad (experiments, full checks,
  cloned outputs) must be removed when done. List yours with
  python3 <absolute path to worktree-audit.py> audit --repo <repo> --team <slug>
  and, only after the user agrees in this session (ask every time), run
  python3 <absolute path to worktree-audit.py> cleanup --repo <repo> --confirm <paths…>
  (it copies files missing from the main checkout back first). Run disk-heavy work one at a time and
  check `df` first; if free space is below the repo's minimum, clean up before running. Record every
  temporary worktree you created, removed or kept (with the reason) in the handoff record.
Reporting: every wrap-up recap and final message must be short and START with a status symbol
  (✅ done / ⚠ needs decision / 🔴 blocked / 進行中) followed by the handoff record path.
  Details go only in the handoff record.
[Continuous mode only] Before starting each new piece of work run:
  python3 <absolute path to team.py> team-check --team <slug>
  Non-zero exit = team stopped or past deadline: start nothing new, wrap up or list in-flight work,
  update the handoff record, then report to the brain.
```

## 3. 持續模式（可選）

使用者在 `/team` 參數帶截止（`做到 23:00`、`3h`、`直到停止`），或中途說「持續到 …」「一直做到我喊停」時啟用。啟用後由 plugin 的 Stop hook 推動：有線在跑時讓大腦休息等子 session 通知；全部結束時叫大腦從確認過的清單取下一輪；截止、使用者停止、達回合上限（預設 300）或連續 3 輪 repo 沒變化時自動結束（macOS 會發通知）。

1. 啟用：

   ```bash
   python3 "$T" start --team <slug> --goal "<整體目標>" --done "<驗收>" --until "<截止>" --repo "<repo>"
   ```

   `--until` 用 `HH:MM`、`YYYY-MM-DD HH:MM`、`3h`、`90m`；「直到停止」用 `stop`。slug 已用過（之前停止過又要重啟）時，先確認沒有線還在跑，再加 `--force`。
   - 開工前就給了截止：先啟用，再開子 session。
   - 已在持續模式中，使用者說「截止改到 02:00」「再做 2 小時」「改成直到我喊停」：跑 `python3 "$T" until <新截止>`（「再做 2 小時」先換算成絕對時間；「直到停止」用 `stop`），只改截止、不動各線狀態，並更新 `TEAM.md`。不要用 `start --force`（會清掉各線登記）。
   - 中途啟用：對每條還在進行的線跑 `line <線名> running`（或 `waiting-user`），並用 `SendMessage` 通知該子 session 從現在起開新工作前跑 `team-check`。
2. 線狀態：`python3 "$T" line <線名> running|waiting-user|done|cancelled`。`start_session` 成功後才標 `running`，失敗就不標（自動輪次被拒時依第 4 節「派工判斷」改提案卡）。大腦自己跑的 subagent 或背景工作也登記成一條線，避免 hook 在它跑時推進下一輪。線的工作結束就標 `done` / `cancelled`，不必等封存。每次被叫醒時，用 `mcp__ccd_session_mgmt__list_sessions`（`linked: true`）核對各線狀態並更新。
3. 下一輪：沿用同一個 slug、整合分支與已確認的大方向與驗收（不重跑對焦），只從未完成的 `U…` 與 `TEAM.md`「待辦清單」已確認區取工作，直接開新線，不逐一和使用者核對；決策記在 `TEAM.md`。新發現的工作（優化、補測試、review 發現）寫進「提案」區，使用者確認後才算可做，不自己開工。沒有可做項時跑 `python3 "$T" stop --done`，主視窗回報完成項與提案，請使用者挑下一批。只有改方向或驗收、合回 main、push、production / DB 才找使用者，提問前先跑 `python3 "$T" ask`（讓 Stop hook 放行一次）。
4. 使用者說「停止」「停」或同義說法：立刻跑 `python3 "$T" stop`（寫入停止標記，各線在下次 `team-check` 時才會發現；要立刻停就另外 `SendMessage` 通知各線），向使用者總結並列出仍在跑的線，問要不要停掉。確定已無值得做的事時跑 `python3 "$T" stop --done`。
5. 查狀態：`python3 "$T" status`。

## 4. 和使用者互動

- **使用者只需要對大腦說話**：補充、交辦與回答都可以在大腦講，大腦用 `SendMessage` 轉給負責的線。
- **線內問題**：影響目標或驗收的取捨，子 session 在自己的對話問並標成等使用者（`Q` 編號），同時通知大腦；大腦在進度表該列標 ⚠，附問題摘要與子 session 連結。使用者在哪邊回答都算；在大腦回答時，大腦附問題編號原文轉給該線，子 session 確認收到後才拿掉 ⚠。
- **回報大腦處理**：跨線介面、要動別條線的檔案、push / production / DB / public contract。
- **交辦項目**：使用者在大腦交代的每一件事（條列的每一項、試玩回饋的每一點）編號 `U1`、`U2`…，記進 `TEAM.md` 交辦表。收到時主視窗只回一行確認拆法，例如「收到 3 項：U7 賣出道具、U8 倉庫格數、U9 配件規則」。有 commit、測試或使用者確認等證據才標完成，不憑子 session 回報。跨多條線的項目仍只有一個編號與一條負責線，各線證據都齊才完成。使用者取消的項目標「已取消」並通知相關的線；那條線還有其他工作就不停線。
- **派工判斷**：
  - 新工作接續某條線進行中的事、且在它的檔案範圍內，交給那條線。
  - 目標獨立、範圍和現有的線都不同，或範圍相同但原本的線已完成，就開新的子 session（新線名，從舊線交接紀錄接手，brief 與開法照第 2 節）。
  - 獨立工作會動到進行中線的檔案時，排在那條線之後。
  - 自動輪次（Stop hook 或其他 session 叫醒的回合）裡 app 可能拒絕開 session：被拒就改成提案卡，進度表該列寫「⚠ 待你按開始」，再跑 `python3 "$T" ask` 停下。

## 5. 主視窗＝進度表

使用者在大腦主視窗只看進度表，細節點進子 session、看 `TEAM.md` 或跑 `/team status`。

- 進度表就是大腦的任務清單（`update_plan`）。每次整份重送 `items`，1–12 列，依序：
  - 第一列「大腦｜…」：唯一的 `in_progress`，用白話寫大腦自己的狀態（例如「大腦｜已合入整合分支（9713db9）；2 條線進行中」）。這列每輪結束會被 app 自動打勾，每次重送都明確設回 `in_progress`。
  - 未完成的交辦項目：「U3 配件規則 → lobby｜⚠ 等你選 (a)/(b)」。
  - 各線（含大腦自己跑的 subagent 或背景工作，例如「review 第二輪」）：實際狀態寫在列文字，等使用者的加 ⚠。
  - 已完成項保留 `completed`，不改回未完成；同範圍重新開工時新增一列（例如「review 第三輪」）。
  - 放不下時依序：移除最舊的已完成項、把線合併成組、最後留一列「其他 N 項（見 `/team status`）」；⚠ 項優先留在表上。完整清單在 `TEAM.md`。
- **每次被叫醒**：先核對各線與交辦項目狀態，處理可合併、可開的依賴線與可封存的線，每次都重送進度表一次（讓最新訊息底下永遠是最新進度），新連結與測試結果記進 `TEAM.md`。子 session 的通知可能延後或沒送（例如使用者直接在子 session 對話的回合），所以以 session 實際狀態與交接紀錄為準，不只等通知。
- **主視窗文字**：一般回合整輪只寫一行（例如「進度表已更新」或「✅ 結帳線已合入（a9aee45）；⚠ U3 等你選 (a)/(b)」），✅ / ⚠ 擠進同一行，⚠ 的細節與連結放進度表。只有 🔴 重大風險可以另寫幾行。對焦、拆法提案、`/team status` 與最終報告照各自格式。
  - 大腦自己做的決定（不需使用者拍板的）只寫進 `TEAM.md`，主視窗不寫理由。
  - 回覆子 session 的訊息時，主視窗只寫一句或不寫，不轉述內容。
  - 不寫進行中自述（「正在…，接著…」）；wrap_up 需要時只寫一句指向 `TEAM.md`。
  - 細節（review 結論、各線修正內容、測試數字）寫進 `TEAM.md` 與交接紀錄，使用者說「詳情」、跑 `/team status` 或點進子 session 才展開。
- 每次被叫醒另跑一次 `python3 "$W" audit --repo <repo> --team <slug>`（只讀）；剩餘空間低於門檻（預設 20 GiB）時，主視窗用 🔴 列出可刪的暫存 worktree 與預估可釋放空間，請使用者決定（見第 6 節「暫存 worktree 與磁碟」）。
- 大腦自己的 Bash 一律短、前景執行；全量測試、合併後驗證、長時間建置交給負責的線或 subagent，大腦只依合併後 SHA 核對證據。

## 6. 整合

1. 子 session 完成時，讀它的交接紀錄並驗收（看 commit 與測試證據，不只看回報）；依依賴順序合回整合分支，跑跨線驗收。合到整合分支不用問使用者。
   合入並驗收後，符合下方「封存」條件的線就封存。
2. 衝突或跨線驗收失敗：判斷歸屬後，用 `SendMessage` 交回負責的子 session 修；該線已封存就依「派工判斷」開新線接手。
3. 全部完成後，向使用者報告整體結果（做了什麼、驗收結果、風險、未驗證項目），並詢問是否合回 main。**合回 main、push、production、DB 一律先問使用者**；持續模式中也一樣。

### 封存

使用 `/team` 即代表同意大腦封存**本團隊開出的**子 session（只封存、不刪除，使用者隨時可在側欄取消封存）。

- 條件：已合入整合分支、大腦已讀交接紀錄並驗收、沒有等使用者、沒有在跑或排隊的工作、沒有掛在它身上未完成的交辦項目。
- 封存前確認需要的成果都在已 commit 的分支或 `TEAM.md` 記載的位置，不只留在 worktree 的未追蹤檔。
- 封存前用 `python3 "$W" audit --repo <repo> --team <slug>` 確認該線沒有殘留的暫存 worktree；有就請該線或使用者處理（見下方「暫存 worktree 與磁碟」），或在 `TEAM.md` 記下保留原因。
- 持續模式中先跑 `python3 "$T" line <線名> done`，再用 `mcp__ccd_session_mgmt__archive_session` 封存，成功才在 `TEAM.md` 工作線表標「已封存」，主視窗不另外說。
- 該 session 底下有本團隊以外的 session（例如使用者自己開的）就不封存。
- 封存被拒或跳出核准提示時不重試，在 `TEAM.md` 標「可封存」。
- 持續中的線不封存。

### 暫存 worktree 與磁碟

各線在自己 scratchpad 另開的 git worktree（試驗、全檢、用 clone 複製的產物）不會被 app 自動清掉，累積起來會吃滿磁碟。`worktree-audit.py` 負責盤點與收尾：

- `audit`：只讀。列出每個暫存 worktree 的判定（可刪 / 保留 / 可 prune）、所屬線（依 `TEAM.md` 與交接紀錄比對）、HEAD 是否已在分支上、未提交變更、預估可釋放空間（APFS clone 用 `du` 看不出實際佔用，改算建立後新寫的檔），以及剩餘空間。有 HEAD 不在任何分支上、未提交變更、未追蹤檔、程序 cwd 在裡面等情況一律「保留」。app 管理的 session worktree（`.claude/worktrees/`）只列出、不收。
- `cleanup`：不帶 `--confirm` 只印計畫；帶 `--confirm <路徑…>` 才刪，只接受判定為「可刪」的暫存 worktree。刪前先把主目錄沒有的檔複製回去（不覆蓋主目錄已有的檔），移除 worktree 但保留分支，最後 `git worktree prune`。
- **刪除一律逐次經使用者同意**，不自動刪；各線收自己開的，結果記進交接紀錄。
- 吃空間的動作（全檢、大量產物）一次只跑一個；跑前先看 `df`，低於該 repo 要求的下限就先收暫存 worktree，不硬跑。
- repo 特有的判斷放在該 repo 的 `.claude/worktree-audit.json`，由該 repo 自己維護，例如只掃 `output/`：

  ```json
  {"scan_roots": ["output"], "exclude_globs": ["output/cache"]}
  ```

## 7. 進行中

- context 壓縮或續接後，先重讀 `TEAM.md` 與各線交接紀錄再繼續。
- 使用者在大腦交代新事項：依第 4 節編號並回一行確認拆法，再依「派工判斷」交給現有的線或開新的子 session。
- 使用者在大腦回答某條線的問題：用 `SendMessage` 附問題編號原文轉給該線，子 session 確認收到後才拿掉該列的 ⚠。
- 使用者要開新的大階段時，同一個主 session 可以再跑一次 `/team`（新的 slug、重新對焦）；上一輪若在持續模式，先跑 `python3 "$T" stop` 並核對、收尾仍在跑的線，再把上一輪的 `TEAM.md` 狀態標為已結束。持續模式內的自動輪次不算新階段，沿用原 slug。

## 8. 查看進度（`/team status`）

只讀：不改檔、不派工、不開或封存 session；唯一的副作用是第 0 點的 `ask` 與第 4 點的進度表。可以在大腦或任何其他 session 跑；不在大腦跑時不叫醒大腦。

0. 本 session 是某團隊持續模式的大腦（`python3 "$T" status --json` 成功且 `status` 為 `active`）時，先跑 `python3 "$T" ask`，再做任何回覆或提問，讓這輪只回報進度。
1. 找團隊：有帶 slug 用它；沒帶時，本 session 是某團隊的大腦或工作線就用那個團隊，否則列出 `~/.claude/teams/*/TEAM.md` 中狀態為進行中的團隊；只有一個就用它，多個就請使用者選。
2. 讀 `TEAM.md`（工作線表、交辦表、最近的跨線決策與里程碑）、各線交接紀錄開頭與 `python3 "$T" status --team <slug> --json`（沒有持續模式時略過）；用 `mcp__ccd_session_mgmt__list_sessions`（`include_archived: true`）依 `TEAM.md` 記的 session id 對照各子 session 的實際狀態（working / needs_input / idle / 已封存），清單裡沒有的用 `mcp__ccd_session_mgmt__get_session` 查，查不到就寫「未知」。完成與否以交接紀錄的證據為準。另跑 `python3 "$W" audit --repo <repo> --team <slug>`（只讀）取得暫存 worktree 與剩餘空間。
3. 照下面格式回覆，不加其他說明：

```text
<團隊名> <slug>｜<持續模式與截止>｜<整合分支> <SHA>（main 是否已合入，不確定寫未知）

你交辦的事
☑ U1 <內容> → <線>｜<證據>
☐ U3 <內容> → <線>｜⚠ <等你什麼>
…

各線
▶ <線>  <一句狀態>
⚠ <線>  等你回答 → [子 session 連結]
☑ <線>  <完成內容>（已封存）
…

⚠ 等你決定
- <線或 U 編號>：<問題>；建議 <答案>

最近里程碑（最多 3 筆）
- <時間> <一行與 commit>

磁碟｜剩 <X> GiB；暫存 worktree <N> 個，可刪 <M> 個（約 <Y> GiB）
```

剩餘空間低於門檻時，在「⚠ 等你決定」加一項：列出可刪的暫存 worktree（路徑、所屬線、要先複製回去的檔），請使用者決定是否清理；不在 status 裡刪。

4. 本 session 是查詢的這個團隊的大腦時，另依第 5 節重送一次任務清單；查別的團隊時不動任務清單。
