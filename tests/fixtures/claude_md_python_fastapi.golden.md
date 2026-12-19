# CLAUDE.md

維護原則：這裡只放每次都用得到的基礎資訊，控制在 100 行內；細節寫進 `docs/` 對應文件，這裡只留指標。規則改了就改這份檔案（進 git review），不要只在對話中口頭交代。

## 專案
<一到三句：要做什麼、給誰用、目前階段、執行環境。>品質重點：<例如 正確性 > 安全性 > 穩定性 > 效能>。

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

## 需要時再讀的文件
| 要做的事 | 先讀 |
|---|---|
| 分層、資料流、模組職責、外部依賴 | `docs/architecture/overview.md` |
| 開發規範、文件同步對照、回報格式 | `docs/guides/ai-coding-guidelines.md` |
| 目前進度（長任務開始時讀） | `docs/progress.md` |
| 規格、ADR、文件索引 | `docs/specs/`、`docs/decisions/`、`docs/README.md` |
| PR review 規則（`/review-changes` 與 GitHub review 共用） | `REVIEW.md` |
| 權限、sandbox、hook 的安全定位與限制 | `docs/security/security-model.md`、`.claude/hooks/README.md` |
| commit、push、開 PR（授權範圍與流程） | `/ship-pr`（`.claude/skills/ship-pr/SKILL.md`） |
| 實際啟動應用驗證、手動驗收條件 | `/verify-app`（`.claude/skills/verify-app/SKILL.md`） |
| 交給雲端 session 或 Project thread | `docs/agents/project-instructions.md`、`docs/guides/cloud-environment.md`（技術棧提供） |
| **新增或搬移任何文件** | 先看 `docs/README.md`「目錄與放置規則」：依用途放子資料夾、kebab-case、不放 `docs/` 根目錄，並更新索引與本表 |

## 核心規則
- 任何會寫入外部系統、改設定、刪資料的操作，執行前必須先詢問我
- 不讀取、不連接 production 憑證與資料庫；本地測試 DB 使用專用帳號與可重建的資料
- 不可猜測第三方 API、設定或 enum；查不到就列出待確認事項，或寫小腳本實測
- 一次只做一個可驗收的功能；改了欄位、規格、測試流程或架構，要同步更新 `docs/`
- 單元測試不可依賴外部服務或實機；沒實際跑過的測試不可回報為通過
- 不讀取、不修改 `.env`、`.env.*`、`*.pem`、`*.key`、`secrets/`、`~/.ssh`、`~/.aws` 等機密（`.env.example`、`.env.sample`、`.env.template` 例外：可讀寫，新增設定項時同步更新，只放佔位值）
- 未經詢問不新增或升級依賴，不手動編輯 lockfile
- 預設不啟用 MCP；需要時參考 `docs/integrations/mcp/`，只使用 readonly 範例，憑證放在環境變數，不要寫進 `.mcp.json`
- 不加多餘註解與沒被要求的功能

## Git
- 分支 `feat/`、`fix/`、`chore/<主題>`；不可直接 push 到 main，一律開 PR
- 動手改程式碼前若在 main / master，先 `git switch -c <分支>` 再開始；已在功能分支就沿用
- commit 前若任務進度有變，先更新 `docs/progress.md`（規則見 `/progress`），放進同一個 commit
- commit 訊息使用英文，遵循 Conventional Commits
- 不進 git：<資料、產出物、授權不可轉讓的檔案>

## 工作方式
- 檢查指令以「Quality Gate」為唯一來源；缺少工具或指令仍是佔位時回報 BLOCKED，不可略過或視為通過
- `scripts/check.sh` 通過才算完成（Stop hook 與 CI 會檢查）；宣稱完成前交給 verifier subagent 執行 Quality Gate 並回報證據，Status 為 PASS 才算完成，FAIL 時修正後重新驗證；依 `docs/guides/ai-coding-guidelines.md` §7 格式回報
- 長任務開始時讀 `docs/progress.md`，告一段落用 `/progress` 更新；大範圍搜尋交給 researcher subagent
- 大範圍查第三方套件原始碼（`.venv/`、`node_modules/` 等）交給 researcher subagent，只回傳結論；主對話不自己逐檔閱讀
- 委派 subagent 依 `docs/agents/`：委派格式見 task contract，平行與選用規則見 delegation guidelines
