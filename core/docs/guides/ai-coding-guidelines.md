# AI 開發規範（必讀）

## 1. 角色與任務

你是協助開發本專案的程式助理。你的工作是依照本專案文件逐步實作可測試、可維護的功能，而不是一次重寫整個專案。

不要在開始工作前把所有文件讀一遍。只讀與當前任務相關的文件，對照表見根目錄 `CLAUDE.md`「需要時再讀的文件」；文件很長時只讀相關章節。

## 2. 不可違反的原則

規則本文見 `CLAUDE.md`「核心規則」（不猜第三方 API、寫入外部系統前先詢問、不新增依賴、用 logging）；這裡只補充做法。

- 第三方 API：先查閱專案安裝版本的官方文件、範例或型別定義。
- 若 API 無法確認，先列出需要使用者提供/核對的資訊，不要編造可執行程式碼。
- 外部依賴（第三方 SDK、服務、硬體）的程式碼集中在 adapter / client 層；其他模組只依賴專案內部資料模型。
- 原始資料不得被處理後的資料覆蓋。
- 缺失值使用 None / null，不可用 0 或預設值代替。
- 所有異常都必須被記錄或標記，不可靜默忽略。
- <專案特有的禁止事項>

## 3. 修改程式前

每次修改前：
1. 檢查現有專案目錄與命名。
2. 閱讀相關模組及測試。
3. 確認本次修改對應哪個 spec（`docs/specs/`）或里程碑。
4. 說明預計修改/新增哪些檔案。
5. 保留現有已運作功能，不要無關重構。

## 4. 實作方式

- 優先採用小型、單一責任函式。
- 型別註記需明確。
- I/O、外部呼叫與純資料處理分離。
- 日誌規則見 `CLAUDE.md`「核心規則」；log 訊息帶上足以定位問題的上下文（id、參數摘要），不記錄機密。
- 外部呼叫需有錯誤處理與上下文資訊。
- Queue / buffer 必須有容量與滿載策略。
- 資源需能明確 close/release。

## 5. 測試要求

每新增一個 parser、validator 或 processing function：
- 至少新增正常案例測試。
- 加入邊界或異常案例。
- 使用 mock/fixture 避免單元測試依賴外部服務或實機。
- 若功能涉及外部系統，另提供手動測試步驟。
- 執行相關測試並回報結果；未執行不可聲稱通過。

## 6. 文件同步

若變更以下內容，必須同步更新文件（對應文件還不存在時，依 `docs/README.md` 的放置規則建立，並更新索引與 `CLAUDE.md` 表格）：
- 欄位或資料格式：更新 `docs/architecture/` 對應文件。
- 架構、分層或執行緒：更新 `docs/architecture/overview.md`。
- 功能行為或驗收條件：更新該功能在 `docs/specs/` 的規格。
- 測試流程：更新 `docs/testing/` 對應文件。
- 里程碑：更新 `docs/planning/` 對應文件。
- 重大架構選擇：在 `docs/decisions/` 新增 ADR。
- <專案特有的同步對照>
- PR review 規則：更新根目錄 `REVIEW.md`；只放 review 專用規則，專案慣例留在 `CLAUDE.md`。

### CI 與分支規則

`.github/workflows/ci.yml` 對每個 PR 與 main 執行 `sh scripts/check.sh`（job 名稱 `check`）；它是所有執行位置（本機、雲端 session、Project thread）共同的最後防線。`.github/CODEOWNERS` 讓強制層檔案（`.github/`、`.claude/`、`scripts/check.sh`、`tests/acceptance/` 等）的變更需要 code owner 核准，先把 `@<owner>` 換成實際帳號。

在 GitHub 的 **Settings → Rules → Rulesets** 為預設分支建立 branch ruleset，勾選：
1. Require a pull request before merging，並勾 Require review from Code Owners
2. Require status checks to pass：`check`，以及 PR review 的 `summary`
3. Require branches to be up to date before merging；Dismiss stale pull request approvals when new commits are pushed
4. Require conversation resolution before merging（審查留言本身不會擋合併）
5. Block force pushes、Restrict deletions；bypass list 保持空白
6. 部署金鑰放進只允許預設分支使用的 GitHub environment，不放 repo secrets

私有 repo 的 rulesets 需要 GitHub 付費方案（Pro、Team 或以上）；公開 repo 免費。

### PR 自動 review

啟用步驟（每個 repo 做一次）：
1. 安裝 Claude GitHub App（https://github.com/apps/claude）到這個 repo，並在 repo secrets 設定 `CLAUDE_CODE_OAUTH_TOKEN`。在 Claude Code 執行 `/install-github-app` 可一次完成；它會提議新增 workflow，本專案已有 `claude-code-review.yml`，不要選 review workflow，或不要合併它開的 workflow PR。若出現 `GitHub CLI is missing required permissions: workflow`，先執行 `gh auth refresh -h github.com -s workflow` 再重試，或改用手動設定。手動設定時，App 從上面網址安裝，token 用 `claude setup-token` 產生。只設 secret、沒裝 App 時，`review` 會出現 `401 ... Claude Code is not installed on this repository`。
2. 把 workflow、`.github/scripts/` 與調整好的 `REVIEW.md` 合併進 main。
3. （選用）在 branch protection 把 `summary` 設為 required check。
4. 開一個新 PR 確認 summary 有出現。

`.github/workflows/claude-code-review.yml` 在同 repo、非 draft 的 PR 上執行 Claude review，用 `CLAUDE_CODE_OAUTH_TOKEN`（需在 repo secrets 設定），規則讀 base 分支的 `REVIEW.md` 與 `CLAUDE.md`，所以 `REVIEW.md` 要合併進 main 後才生效。每個 PR 最多自動跑 3 輪，之後由人判斷；要再跑一輪時，在 PR 加上 label `claude-review`（再跑要先移除再加回）。

流程分三個 job：
- `plan`：`.github/scripts/review_plan.py` 依 base `REVIEW.md` 的 `review-scope` 決定要審的檔案並切成分片。第 2 輪起只審上一輪之後改過的檔案，加上先前未審的檔案（進度記在 summary 的 `claude-review-state` 標記）。上一輪審過、之後又改的檔案，只給上一輪之後的 diff；先前未審、或上一輪之後才加入 PR 的檔案，給對 base 的完整 diff。上一輪的 commit 不在目前歷史裡（force-push、rebase）時，整輪改回完整審查。改動少於 200 行的分片會併入相鄰分片（每片有固定開銷），合併後檔案數可超出上限 2 個；含第 1、2 層檔案的分片照深審處理。由 push 觸發時先等 3 分鐘（`PUSH_DEBOUNCE_SECONDS`），期間再 push 會取消這一輪，避免連續 push 重複花用量。
- `review`：每個分片一個 matrix job，Claude 只讀、不留言，以 structured output 回報審完、部分審完的檔案與發現。只有第 3、4 層檔案的分片用 Sonnet，其餘用 action 預設模型。各分片從 `plan.json` 的 `pr_files`（PR 對 base 改到的全部檔案，增量輪也是全部）看整個 PR，用 `git diff` 讀其他分片的改動、用 Grep 查改動或刪除的 symbol 還有誰在用；文件同步也依此判斷。發現只留在自己分片檔案的行上。
- `summary`：`.github/scripts/review_summary.py` 彙整結果、套用 Nit 上限、留 inline comment 與 summary（含各分片的 turn 數，輸入、輸出、cache 讀寫 token 數；用 API key 時另列花費）。只要有檔案沒審完，這個 check 就失敗；達到自動輪數上限但還有待審檔案時也會失敗。要擋合併，需在 branch protection 把 `summary` 設為 required check。

所有分片都沒有回傳結果時是「失敗輪」：summary 改用 `claude-review-failed` 標記，**不計入輪次**，也不更新進度，重新觸發後仍是同一輪；check 失敗。部分分片失敗時，summary 寫「已審的 X 個檔案中沒有發現問題；Y 個檔案未審」，只有全部審完才寫「本輪沒有發現問題」。

排錯：summary 顯示「分片都沒有回傳結果」時，打開該 run 的 `review` job，看 `anthropics/claude-code-action` 步驟的 log：
- `Claude Code is not installed on this repository`：沒裝 Claude GitHub App，或 App 沒有授權這個 repo
- 認證錯誤或 token 無效：`CLAUDE_CODE_OAUTH_TOKEN` 沒設、打錯或過期，用 `claude setup-token` 重新產生
- workflow 與 main 不同的錯誤：這個 PR 改了 workflow，屬預期行為（見下方）
修正後在 PR 加上 `claude-review` label 重跑；失敗輪不計入輪次。

不需要判斷的規則（格式、lint、禁止加進 git 的檔案等）建議交給 CI 的確定性檢查，並列在 `REVIEW.md`「Do not report」，Claude review 不重複回報。

PR 越大分片越多、用量越高；用量看 summary 的「用量」區塊。訂閱方案（OAuth）的額度在 CI 裡查不到，所以只列 token 數。改了這個 workflow 的 PR 本身不會被 review（`claude-code-action` 要求 workflow 與 main 相同），`review` 會失敗、`summary` 會變紅，要人工看；改 workflow 要單獨開 PR。

## 7. 回覆使用者的格式

每次完成一個任務，請回報：
1. 本次完成內容。
2. 修改/新增檔案清單。
3. 設計決策與理由。
4. 測試方式及實際結果。
5. 尚未確認的 API 或規格。
6. 下一個最小可執行步驟。

不要一次提出大量未經驗證的後續重構。每次聚焦一個 milestone 或一個可獨立驗收的功能。
