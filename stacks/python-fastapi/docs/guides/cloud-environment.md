# 雲端 session 環境設定（python-fastapi）

在 claude.ai/code 建立雲端環境時，把下面各欄貼進對應設定。雲端 session 會在 Claude 停下前執行 `scripts/check.sh`（Stop hook，`CLAUDE_CODE_REMOTE=true` 時自動啟用），所以 setup script 必須讓測試能直接跑起來。

## 各欄內容

```
# Network access：Limited，勾選 Allow package managers
# Allowed domains：只列測試真正需要的主機

# Setup script（約 5 分鐘內完成才會快取）
pip install uv
apt-get update && apt-get install -y postgresql
service postgresql start
su postgres -c "psql -c \"CREATE USER test WITH PASSWORD 'test' CREATEDB\""
su postgres -c "createdb -O test app_test"

# Environment variables（只放測試值）
DATABASE_URL=postgresql+asyncpg://test:test@localhost:5432/app_test

# Network secrets：不設，除非整合測試需要 staging 金鑰
```

資料庫名稱、帳號與連線字串請對照 `app/core/config.py` 與 `tests/conftest.py` 調整；只使用可重建的測試資料。

## 使用前確認

- 先 push 分支再開雲端 session：雲端從 GitHub clone，看不到本機未 push 的 commit
- repo 必須安裝 Claude GitHub App（PR 自動 review 已經需要）；沒裝時 `claude --cloud` 會改為上傳本機 repo，包含未 commit 的變更
- 雲端不會帶入本機 `~/.claude` 的設定（全域 `guard_secrets.py`、autoMode、沙箱），也沒有本機的機密檔與 SSH 金鑰；需求要寫進 prompt，專案層的 deny rules、hooks 與 Stop hook 仍會套用
- 終端機使用方式：第一次先執行 `/remote-env` 選擇環境，之後用 `claude --cloud "<任務>"` 派工
- 完成標準與派工範本見 `docs/agents/project-instructions.md`

## 各執行位置的防護

| 防護 | 本機 | 雲端 session | Project thread |
| --- | --- | --- | --- |
| 全域 `guard_secrets.py`、`~/.claude` 設定（autoMode、沙箱） | 有 | 無 | 無 |
| 專案 deny rules 與 hooks（含 Stop hook） | 有 | 有 | 無 |
| CI（`check`）、CODEOWNERS、branch ruleset | 有 | 有 | 有 |

Project thread 連專案層設定都不套用，CI 與 branch ruleset 是它唯一的硬性防線。
