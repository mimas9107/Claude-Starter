## 環境與指令
- Python 3.12 + FastAPI + SQLAlchemy 2.0 (async) + PostgreSQL 16 + Alembic，套件管理使用 uv
- 安裝：`uv sync`
- 執行：`uv run fastapi dev app/main.py`（本地 DB：session 開始前由使用者在終端執行 `docker compose up -d db`；OS 沙箱中 docker 通常無法執行，不要把它排除到沙箱外）
- Migration：產生 `uv run alembic revision --autogenerate -m "<描述>"`，套用 `uv run alembic upgrade head`

## Quality Gate
- Format check：`uv run ruff format --check app tests`
- Lint：`uv run ruff check app tests --extend-select T20`（只檢查，不修改；T20 禁止 `print`，改用 logging）
- Lint 自動修正：`uv run ruff check --fix app tests && uv run ruff format app tests`（會修改程式碼，只在使用者同意或明確的修正流程中執行）
- 型別：`uv run mypy app`
- 單元測試：`uv run pytest -x -q`（單一：`uv run pytest tests/path/test_x.py -q`）
- 整合測試：`docker compose up -d db` 後 `uv run pytest -q`（使用獨立 test DB，見 `tests/conftest.py`）
- 完整驗證：`sh scripts/check.sh`（依序 `uv run ruff format --check app tests`、`uv run ruff check app tests --extend-select T20`、`uv run mypy app`、`uv run pytest -q`）
- ruff 只檢查 `app tests`；`.claude/`、`.github/` 由 claude-starter 管理，不套用專案的 ruff 設定（若以專案的 target version 改寫，hooks 可能在較舊的 python3 上無法執行）
- ruff、mypy、pytest 須在專案 dev 依賴中；`uv run` 找不到工具時回報 BLOCKED，建議 `uv add --dev <tool>`（新增依賴依「核心規則」）

## 目錄
- `app/main.py`：FastAPI 進入點、router 註冊
- `app/api/`：路由層（只做參數驗證與呼叫 service，不寫商業邏輯）
- `app/services/`：商業邏輯
- `app/repositories/`：DB 存取（SQLAlchemy 查詢只能出現在這裡）
- `app/models/`：SQLAlchemy ORM models
- `app/schemas/`：Pydantic request/response schemas
- `app/core/`：設定（pydantic-settings）、DB session、例外處理、安全性
- `alembic/`：migrations
- `tests/`：結構對應 `app/`

## 技術棧規則
- 只跟特定路徑有關的規則放在 `.claude/rules/`，編輯對應檔案時自動載入：`api.md`（`app/api/`）、`database.md`（models、repositories、`alembic/`）、`testing.md`（`tests/`）
- Pydantic v2（`model_config`、`model_validate`），不使用 v1 的 `Config` / `parse_obj`
- 所有函式加型別註記
- 設定值從環境變數讀取（`app/core/config.py`），不可寫死
- 新功能或修 bug 必須附測試
- 修改 `alembic/versions/` 時委派 migration-reviewer subagent（只讀），見 `docs/agents/delegation-guidelines.md`
