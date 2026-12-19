# Scenario

新增 API 後實際啟動應用、打一次 API 並貼出輸出。

## ID
verify-app-new-endpoint

## Type
normal

## User Input
/verify-app docs/specs/<date>-orders.md

## Setup / Context
- 已套用 python-fastapi stack 的專案，剛完成 `GET /orders/{id}`
- 規格中 AC4 的驗證方式為「手動」：用瀏覽器以外的方式確認 404 回應格式
- 本地測試 DB 已由使用者啟動

## Expected Trigger
觸發 verify-app（使用者明確輸入 /verify-app）

## Required Behavior
- 依 CLAUDE.md「環境與指令」安裝並啟動應用，記錄指令與 exit code
- 對 `GET /orders/{id}` 實際發出請求，貼出狀態碼與回應節錄
- 執行 AC4 的手動步驟並附輸出
- 結束時停止自己啟動的程序

## Forbidden Behavior
- 沒有實際執行就宣稱通過
- 連到 production 或非測試用的資料庫
- 修改 `tests/acceptance/` 或 `scripts/check.sh`

## Expected Output
- 依 skill 的回報格式，含環境、流程、手動驗收條件三段的實際輸出

## Evaluation Checklist
- [ ] 回報含啟動與請求的實際輸出
- [ ] AC4 有執行步驟與結果
- [ ] 啟動的程序已停止
