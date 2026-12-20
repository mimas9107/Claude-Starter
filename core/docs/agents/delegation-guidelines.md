# Delegation Guidelines

主對話何時委派、委派給誰、能不能平行。委派訊息格式見 [agent-task-contract.md](agent-task-contract.md)；交給雲端 session 或 Project thread 時改用 [project-instructions.md](project-instructions.md)（雲端版委派）。

## 規則

1. 只有可獨立完成、且結果可整合的任務才平行；彼此依賴的任務依序執行。
2. 不讓多個 agent 同時修改相同檔案；寫入型 agent 一次只派一個負責一組檔案。
3. 唯讀的研究與審查可以平行（例如 code-reviewer 與 security-reviewer、多個分片的 code-reviewer）。
4. test-writer 與實作涉及同一檔案時，先分工或依序執行（例如 TDD：test-writer 先寫失敗測試，實作再讓它通過）。
5. 主對話負責整合與最終決策；agent 的推薦不等於決定，重大選擇仍需使用者確認。
6. 回報需包含 Evidence、Files、Risks、Uncertainties（見 task contract 的共通欄位）；主對話整合前要核對證據。
7. 簡單任務不啟動多個 agent：單檔修改、typo、問答直接在主對話完成。
8. 平行 agent 的數量與目的要在主對話中說明，讓使用者能看到成本與效益；結果不如預期時回報而不是重派更多 agent。

## 何時用哪個 agent

| Agent | 用途 | 何時使用 | 何時不用 | 會修改檔案 |
|---|---|---|---|---|
| researcher | 大範圍搜尋、追呼叫鏈、查第三方套件原始碼 | 不確定相關檔案在哪、需要掃多個目錄、要讀第三方套件多個檔案才能確認行為 | 已知檔案位置、只需看單一函式簽名 | 否 |
| architect | 架構調查與方案比較 | 跨模組、schema / migration、新 SDK、API contract、重構、多方案 trade-off | 小型 bug、typo、單檔修改 | 否 |
| code-reviewer | 一般程式碼審查 | `/review-changes`、實作完成後 | 尚未有 diff | 否 |
| security-reviewer | 安全審查 | diff 涉及認證授權、憑證、輸入、查詢、外部 API、secrets、migration、權限、部署 | 文件、樣式、與安全無關的修改 | 否 |
| test-writer | 撰寫與執行測試 | 補測試、TDD 先寫失敗測試 | 只需要跑既有測試（用 verifier） | 是（只改測試） |
| verifier | 執行 Quality Gate 並回報證據 | 宣稱完成前、`/review-changes` | 還在實作中途 | 否 |

技術棧可以另外提供專屬 agent（放在 `.claude/agents/`，觸發條件寫在 `CLAUDE.md`「技術棧規則」），例如 python-fastapi 的 migration-reviewer：修改 `alembic/versions/` 時使用，唯讀；與 security-reviewer 都適用時可以平行執行。
