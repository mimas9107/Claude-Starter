#!/bin/sh
# Quality Gate 唯一入口：Stop hook、verifier、CI 共用。填入此技術棧的檢查指令後移除下面兩行。
# 參考 stacks/python-fastapi/scripts/check.sh：set -eu、cd 到專案根目錄、依序 format check → lint → 型別 → 測試。
echo "BLOCKED: scripts/check.sh 尚未填寫 Quality Gate 指令" >&2
exit 1
