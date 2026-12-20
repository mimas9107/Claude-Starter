#!/bin/sh
# Quality Gate 唯一入口：Stop hook、verifier、CI 共用。任一步失敗即以非 0 結束。
# 只檢查不修改；要自動修正請用 CLAUDE.md「Quality Gate」的「Lint 自動修正」。
set -eu
cd "$(dirname "$0")/.."
uv run ruff format --check app tests
uv run ruff check app tests --extend-select T20
uv run mypy app
if [ "${CLAUDE_STARTER_SKIP_ACCEPTANCE:-}" = "1" ]; then
  # Stop hook：tests/acceptance/ 尚未 commit（等待使用者審閱），先不跑驗收測試；CI 與 verifier 一律全跑
  uv run pytest -q -m "not acceptance"
else
  uv run pytest -q
fi
