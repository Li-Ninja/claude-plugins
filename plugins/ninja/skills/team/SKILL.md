---
name: team
description: 大項目分流：Claude 當唯一大腦，和使用者對焦後拆成多條工作線，各線由大腦派背景 subagent 在各自 worktree 執行，使用者看本機看板（board.html）掌握全局。只在使用者輸入 /team 時使用。
argument-hint: "[大概方向]；[做到 <HH:MM|3h|直到停止>]（可省略）  |  status [slug]"
disable-model-invocation: true
---

# /team — 大項目分流（單一大腦＋看板）

使用者輸入：$ARGUMENTS

參數是 `status`（可帶 slug）時只做第 7 節。

本檔自成一套，不依賴使用者其他設定。只用 Claude：各線由大腦用 Agent 工具派的背景 subagent 執行，不派外部工具或其他帳號。

**舊模式（每線一個子 session）只在使用者明說「用子 session」時用**，流程見本 skill 目錄的 `sessions-mode.md`。

工具（python3 標準函式庫）：

```bash
T="${CLAUDE_PLUGIN_ROOT}/scripts/team.py"            # 持續模式狀態與 Stop hook
B="${CLAUDE_PLUGIN_ROOT}/scripts/team-board.py"      # 看板 board.html
U="${CLAUDE_PLUGIN_ROOT}/scripts/team-usage.py"      # 換算用量
W="${CLAUDE_PLUGIN_ROOT}/scripts/worktree-audit.py"  # 暫存 worktree 盤點與收尾
```

若變數沒有被展開成實際路徑，改用本 skill 目錄往上兩層的 `scripts/`。第一次用時把展開後的**絕對路徑**記進 `TEAM.md`，brief 裡也一律寫絕對路徑（subagent 沒有這個變數）。

## 0. 原則

- **一個大腦**（本 session）：對焦、拆線、寫 brief、派 subagent、驗收、commit gate、更新 `TEAM.md` 後重產看板。不親自做各線實作，也不開子 session。
- **線＝背景 subagent**：每條線一個 worktree 與分支，由該線的 subagent 在裡面工作。同一條線的下一批用 `SendMessage`（帶該 subagent 的 agentId）接續，保留它的上下文；`SendMessage` 不可用或接不上時，開新的 subagent 並附交接紀錄。effort 預設 `high`、機械性的線 `medium`，不高於大腦（派工時帶 Agent 工具的 `effort`）。
- **大腦省 context**：大腦不大量讀檔、不跑長指令。subagent 回報限 30 行，大腦只重算會改變決策的 2～3 個數字（測試數、commit SHA、關鍵門檻），其餘信回報與 git 證據。全量測試、合併後驗證也派 subagent。
- **不輪詢**：subagent 完成時 app 會叫醒大腦；大腦派完就結束這一輪，不 sleep、不反覆查。
- **主對話**：一般回合只寫一行（✅／⚠／🔴，擠同一行），細節放看板與 `TEAM.md`；🔴 重大風險可另寫幾行。對焦、拆法提案、`/team status` 與最終報告照各自格式。大腦自己的決定只寫 `TEAM.md`。
- **任務清單**縮成：第一列「大腦｜<白話狀態>」（唯一進行中，每次重送都設回）、⚠ 項、各線一列；完整內容在看板。
- **邊界**：合回 main 先問使用者；push、production、DB、public contract 一律找使用者。目標 repo 的規則（分支、commit、測試、push）優先於本檔預設。

## 1. 對焦（只讀）

1. 讀目標 repo 的 `AGENTS.md` / `CLAUDE.md`、狀態文件與 `git status`（只讀必要的；大範圍定位派唯讀 subagent）。查得到的不問。
2. 確認大腦的模型與 effort（桌面版用 `mcp__ccd_session_mgmt__get_session`，`session_id: "self"`；不讀環境變數）。建議 `high`；`xhigh` 只在使用者指定時用。subagent 沿用大腦模型，effort 不高於大腦。
3. 只問查不到又會改變方向的事，問答卡一次問完：目標、驗收、不做什麼。
4. 拆法提案（問答卡確認）：每條線的名稱（小寫英數與連字號，最多 40 字）、目標、驗收、檔案範圍、effort；整合分支名（例如 `team/<主題>`）；共用檔案（介面、型別、設定）歸哪條線；依賴順序；待辦清單（使用者原話整理）。平行的線不可改同一批檔案。

使用者確認前不開分支、不派 subagent。

## 2. 開工

1. 從 base（預設 main 目前 commit）開整合分支，記 base SHA。每條線從整合分支開 worktree 與分支：`git worktree add <路徑> -b <本線分支> <整合分支>`，放在目標 repo 允許的位置（例如 `.claude/worktrees/<slug>-<線>`，確認已被 ignore）。
2. 建團隊目錄 `~/.claude/teams/<slug>/`（slug 用整合分支名把 `/` 換成 `-`；只能英數、`.`、`_`、`-`，英數開頭），寫 `TEAM.md`（格式見第 3 節）。不寫進目標 repo。
3. 寫各線 brief（英文，業務名詞保留原文；格式見下方範本）。
4. 派工：Agent 工具，`description` 寫「<線>: <這批工作>」、`prompt` 放 brief、帶 `effort`；能選背景執行就選背景。記下回傳的 agentId，寫進 `TEAM.md`「Job 帳」；持續模式另跑 `python3 "$T" line <線> running --job <agentId>`。
5. 重產看板：`python3 "$B" --team <slug>`（前景、很快）。
6. 第一次開工時回報（這次可多於一行）：整合分支、各線與 agentId，以及：
   - 「用瀏覽器打開 `file://<HOME>/.claude/teams/<slug>/board.html`（桌面版可用 Browser pane；每 30 秒自動重新整理）」
   - 一個 bash 區塊：`python3 <B 的絕對路徑> --team <slug> --watch 30`（請使用者在自己的終端機跑，看板會跟著 `TEAM.md` 與 subagent 狀態更新；大腦不把它掛成背景任務，避免一直被叫醒）

### brief 範本

```text
[Team line brief]
Overall goal: <one sentence>
This line: <name> — goal: <…>; acceptance: <…>
Repo: <path>; integration branch: <branch>; your branch: <branch>; base SHA: <sha>.
Worktree: <absolute path>. Work ONLY there: use absolute paths under it for every file, and start
  every shell command with `cd <worktree> &&`. Owned files: <paths>; everything else is read-only.
Allowed: edit owned files, run the repo's tests/builds, git add/commit on your branch only.
Not allowed: push, merge into main or the integration branch, production, databases, deleting data,
  touching other lines' files. Follow the repo's AGENTS.md / CLAUDE.md for tests and commits.
Assigned user items: <U… numbers>.
You cannot talk to the user. If a decision changes this line's goal or acceptance, stop and report
  `QUESTION: <question>; SUGGEST: <recommended answer>`. Decide reversible details yourself.
Do not start other agents or sessions.
Temporary worktrees: remove any extra worktree you create only after the brain relays user consent;
  list them with `python3 <W absolute path> audit --repo <repo> --team <slug>`. Check `df` before
  disk-heavy work.
[Continuous mode only] Before starting each new batch run
  `python3 <T absolute path> team-check --team <slug>`; non-zero exit = stop, commit what is done, report.
Report ≤30 lines. First line: ✅ done / ⚠ needs decision / 🔴 blocked. Then branch, commit SHAs,
  tests run + results, decisions, open issues.
```

接續同一條線時，`SendMessage` 的內容也照這個格式只寫本批的差異（目標、驗收、新的 `U…` 或使用者的回答）。

## 3. TEAM.md 格式（看板解析用，標題與欄名照抄）

```
# TEAM <slug>（一句話標題）

## 概要
- 目標：<一句>
- 階段：<目前階段>
- repo：<絕對路徑>
- 整合分支：<branch>
- 大腦 sid：<$CLAUDE_CODE_SESSION_ID>
- 開始：<ISO8601，例如 2026-12-10T09:00:00+08:00>

## 工作線
| 線 | 目前工作 | 分支 | 最新 commit | 下一步 | 狀態 |

## 等你決定
| Q | 摘要 | 建議 | 線 | 狀態 |

## 交辦表
| U | 內容 | 線 | 狀態 | 證據 |

## Job 帳
| job | 線 | 開始 | 狀態 |
```

- `job` 填 subagent 的 agentId。看板會依大腦 sid 找到 subagent 的 transcript，自己補上執行狀態、最後活動時間與 STALE（執行中但超過 15 分鐘沒有動靜）。
- `開始` 是本輪用量的起算時間；持續模式以 `team.py start` 的時間為準。
- 其他段落（目標與驗收細節、待辦清單的「已確認／提案」、跨線決策、工具絕對路徑）照舊自由寫，看板不解析。
- `最新 commit` 留空時看板自己查分支；`等你決定` 狀態寫「已答」或「已關閉」就不再顯示；交辦表狀態「完成／已取消」排到後面。
- 看板有「格式問題」紅條時先修 `TEAM.md` 再重產。
- 各線交接紀錄 `~/.claude/teams/<slug>/<線>.md` 由大腦依回報維護（分支、commit、測試、決策、agentId），第一行 `- 狀態：…` 會顯示在看板。
- 看板的「本輪換算用量」：輸入 ×1、快取讀取 ×0.1、快取寫入 ×2、輸出 ×5，以 message id 去重，分大腦本身與各線 subagent。也可直接跑 `python3 "$U" --sid <大腦 sid> --since <開始>`。

## 4. 每次被叫醒（subagent 完成、使用者訊息、Stop hook）

1. 讀完成的 subagent 回報，對 git 證據核對 2～3 個關鍵數字。
2. 驗收通過就把該線合回整合分支（不用問使用者），或用 `SendMessage` 續派下一批；不過就附具體缺口續派。同一份工作兩次不過就找使用者。
3. 回報含 `QUESTION:` 時：在「等你決定」加 `Q<n>`，主對話一行 ⚠ 附建議；持續模式先 `python3 "$T" ask` 再停。使用者回答後用 `SendMessage` 交給該線，狀態改「已答」。
4. 更新 `TEAM.md`（工作線、交辦、Job 帳、交接紀錄）→ 重產看板 → 重送任務清單 → 一行結束。
5. 跑 `python3 "$W" audit --repo <repo> --team <slug>`（只讀）；剩餘空間低於 20 GiB（或 repo 門檻）時 🔴 列可刪清單請使用者決定；刪除用 `python3 "$W" cleanup --repo <repo> --confirm <路徑…>`，逐次經同意。
6. context 壓縮或續接後，先重讀 `TEAM.md` 與交接紀錄再繼續。

## 5. 規則

- **交辦項目**：使用者交代的每一件事（條列的每一項、試玩回饋的每一點）編號 `U1`、`U2`…，記交辦表；收到時一行回覆拆法（例「收到 3 項：U7 …、U8 …、U9 …」）。有 commit、測試或使用者確認才標完成，不憑回報；跨線的項目一個編號、一條負責線；取消標「已取消」。
- **派工判斷**：接續某線進行中的事且在它範圍內 → 該線 `SendMessage` 續派；範圍不同或原線已結束 → 新線（新 worktree、新 subagent）。會動到進行中線檔案的獨立工作排在那條線之後。共用檔案只由指定的線改。
- **worktree 隔離**：每線一個 worktree 與分支；暫存 worktree 用完就收（刪除逐次經使用者同意）；吃空間的動作一次一個。
- **合併**：線驗收後由大腦（或派 subagent）合回整合分支並跑跨線驗收；衝突或跨線驗收失敗時判斷歸屬，交回負責的線修。全部完成向使用者報告（做了什麼、驗收、風險、未驗證項目）並問是否合回 main。
- **線結束**：已合入整合分支、驗收完、沒有等使用者也沒有在跑的 subagent，就在工作線表標完成（持續模式另跑 `line <線> done`）。worktree 若沒有未合入的東西，經使用者同意後 `git worktree remove`。
- **新階段**：同一個大腦可以再跑一次 `/team`（新 slug、重新對焦）；上一輪若在持續模式，先 `python3 "$T" stop`。

## 6. 持續模式（可選）

使用者在參數帶截止（`做到 23:00`、`3h`、`直到停止`），或中途說「持續到…」「一直做到我喊停」時啟用。由 plugin 的 Stop hook 推動：有線在跑時讓大腦休息、等 subagent 完成通知；線上的 subagent 都結束時 hook 會指名那些線叫大腦驗收；全部結束時叫大腦從確認過的清單取下一輪；截止、使用者停止、達回合上限（預設 300）或連續 3 輪 repo 沒變化時自動結束（macOS 會發通知）。

1. `python3 "$T" start --team <slug> --goal "<目標>" --done "<驗收>" --until "<截止>" --repo "<repo>"`（`--until` 用 `HH:MM`、`YYYY-MM-DD HH:MM`、`3h`、`90m`；直到喊停用 `stop`）。slug 用過要先確認沒有線在跑再加 `--force`。改截止用 `python3 "$T" until <新截止>`（「再做 2 小時」先換算成絕對時間），不要 `start --force`（會清掉各線登記）。
2. 每派一個 subagent 就 `python3 "$T" line <線> running --job <agentId>`；續派新開的 subagent 用 `line <線> --add-job <agentId>`。有 subagent 在跑的線算進行中；等使用者回答的線標 `waiting-user`；工作結束標 `done`／`cancelled`。大腦自己跑的背景工作也登記成一條線，避免 hook 在它跑時推進下一輪。
3. 下一輪只從未完成的 `U…` 與 `TEAM.md`「待辦清單／已確認」取工作，直接派，不逐項和使用者核對；決策記在 `TEAM.md`。新發現的工作（優化、補測試、review 發現）只寫進「提案」區，使用者確認後才做。沒有可做項時 `python3 "$T" stop --done` 並回報完成項與提案。只有改方向或驗收、合回 main、push、production／DB 才找使用者，提問前先 `python3 "$T" ask`。
4. 使用者說「停止」「停」或同義說法：立刻 `python3 "$T" stop`，列出仍在跑的 subagent 問要不要停掉（各線在下一次 `team-check` 時也會自己收尾）。
5. 查狀態：`python3 "$T" status`（含各線 subagent 狀態）。

## 7. 查看進度（`/team status`）

只讀：不改檔、不派工；唯一的副作用是 `ask`、重產看板與任務清單。

0. 本 session 是某團隊持續模式的大腦（`python3 "$T" status --json` 成功且 `status` 為 `active`）時，先跑 `python3 "$T" ask`。
1. 找團隊：有帶 slug 用它；沒帶時用本 session 所屬團隊；否則列出 `~/.claude/teams/*/TEAM.md`，只有一個就用它，多個請使用者選。
2. 跑 `python3 "$B" --team <slug>` 重產看板，`python3 "$W" audit --repo <repo> --team <slug>` 取剩餘空間，回覆：
   - 看板路徑（`file://` 打開）
   - 一行摘要：進行中線數／subagent 數、⚠ 數、本輪換算用量、剩餘空間
   - ⚠ 項逐條（Q 編號、摘要、建議）；剩餘空間低於門檻時另列可刪的暫存 worktree，請使用者決定
3. 本 session 是該團隊大腦時重送任務清單。
