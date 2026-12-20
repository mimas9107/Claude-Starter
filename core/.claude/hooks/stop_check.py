#!/usr/bin/env python3
"""Stop hook：`scripts/check.sh` 通過才讓 Claude 停下。exit 2 = 不准停下，stderr 回饋給 Claude。

- 預設只在雲端 session（CLAUDE_CODE_REMOTE=true）執行；本機每次停下都跑完整檢查太慢，
  需要時設環境變數 CLAUDE_STARTER_STOP_CHECK=1（可寫在 .claude/settings.local.json 的 env）
- check.sh 失敗：exit 2，把輸出的最後一段交給 Claude 修正；同一個 session 連續失敗超過
  MAX_TRIES 次就放行並以 systemMessage 提醒，避免無限循環
- check.sh 不存在：exit 2，要求回報 BLOCKED；同樣計入失敗次數
- 計數檔寫不進去時直接放行（沒有計數就無法保證會停）
- tests/acceptance/ 有未 commit 的變更 = 驗收測試等待使用者審閱（/plan-feature 第 7 步），
  此時設 CLAUDE_STARTER_SKIP_ACCEPTANCE=1 執行 check.sh，由 check.sh 排除驗收測試
- 以 run_hook.sh soft 啟動：hook 本身出錯時放行，真正的防線是 CI
- 只用標準庫，Python 3.9+
"""

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

MAX_TRIES = 3
TIMEOUT = 540  # settings.json 的 hook timeout 是 600 秒
LOG_TAIL = 8000
SAFE_ID = re.compile(r"[^A-Za-z0-9_-]")


def use_utf8_stdio():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def enabled() -> bool:
    return (
        os.environ.get("CLAUDE_CODE_REMOTE") == "true"
        or os.environ.get("CLAUDE_STARTER_STOP_CHECK") == "1"
    )


def read_input() -> dict:
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def tries_file(session_id) -> Path:
    name = SAFE_ID.sub("_", str(session_id or "unknown"))[:80]
    return Path(tempfile.gettempdir()) / f"claude-starter-stop-{name}.tries"


def read_tries(path: Path) -> int:
    try:
        return int(path.read_text(encoding="utf-8").strip() or 0)
    except (OSError, ValueError):
        return 0


def acceptance_pending(root: Path) -> bool:
    """tests/acceptance/ 有未 commit 的變更（含未追蹤）。沒有 git 或不是 repo 時視為沒有。"""
    try:
        r = subprocess.run(
            ["git", "--no-optional-locks", "status", "--porcelain", "--", "tests/acceptance"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=10,
            stdin=subprocess.DEVNULL,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0 and bool(r.stdout.strip())


def run_check(root: Path, script: Path, skip_acceptance: bool = False):
    """回傳 (是否通過, 輸出的最後一段)。"""
    env = dict(os.environ)
    if skip_acceptance:
        env["CLAUDE_STARTER_SKIP_ACCEPTANCE"] = "1"
    try:
        r = subprocess.run(
            ["sh", str(script)],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=TIMEOUT,
            stdin=subprocess.DEVNULL,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return False, f"scripts/check.sh 超過 {TIMEOUT} 秒未完成"
    except OSError as exc:
        return False, f"無法執行 scripts/check.sh：{exc}"
    return r.returncode == 0, ((r.stdout or "") + (r.stderr or ""))[-LOG_TAIL:]


def main() -> int:
    use_utf8_stdio()
    if not enabled():
        return 0
    data = read_input()
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or ".")
    script = root / "scripts" / "check.sh"
    tries = tries_file(data.get("session_id"))
    if script.is_file():
        pending = acceptance_pending(root)
        ok, log = run_check(root, script, skip_acceptance=pending)
        if ok:
            try:
                tries.unlink()
            except OSError:
                pass
            return 0
        reason = f"scripts/check.sh 失敗：\n{log}"
    else:
        reason = "scripts/check.sh 不存在，無法確認 Quality Gate。請回報 BLOCKED 並說明原因。"

    count = read_tries(tries) + 1
    if count > MAX_TRIES:
        try:
            tries.unlink()
        except OSError:
            pass
        message = f"scripts/check.sh 連續失敗 {MAX_TRIES} 次，已放行停止；合併前請重跑並修正。"
        print(json.dumps({"systemMessage": message}, ensure_ascii=False))
        return 0
    try:
        tries.write_text(str(count), encoding="utf-8")
    except OSError:
        message = "Stop hook 無法記錄失敗次數，已放行停止；合併前請重跑 scripts/check.sh。"
        print(json.dumps({"systemMessage": message}, ensure_ascii=False))
        return 0
    print(f"（第 {count}/{MAX_TRIES} 次）{reason}", file=sys.stderr)
    print(
        "請修正後再結束。若是檢查本身有誤或缺少工具，不要繞過或修改檢查，回報 BLOCKED 並說明原因。",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
