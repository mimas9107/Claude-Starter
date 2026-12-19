---
paths:
  - "tests/**"
---

# 測試規則

- 結構對應 `app/`；共用 fixture 放 `tests/conftest.py`
- 使用獨立 test DB（見 `tests/conftest.py`），不連開發或 production DB
- API 測試使用 `httpx.AsyncClient` + `pytest-asyncio`
- 單元測試不可依賴外部服務；需要 DB 的測試歸類為整合測試（先 `docker compose up -d db`）
- `tests/acceptance/<slug>/`：`/plan-feature` 由 AC 產生、經使用者審閱後鎖住的驗收測試，從外部打 API（`httpx.AsyncClient`）測真實流程；實作階段不修改，認為有誤時停下說明
- 驗收測試加 `@pytest.mark.acceptance`，並在 `pyproject.toml` 的 `[tool.pytest.ini_options]` 註冊 `markers = ["acceptance: 經使用者審閱的驗收測試"]`
