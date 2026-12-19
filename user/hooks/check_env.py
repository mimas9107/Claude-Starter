#!/usr/bin/env python3
"""全域 SessionStart hook：專案的安全 hook 需要 sh 時，檢查 sh 是否存在。

claude-starter 產生的專案用 `sh .../run_hook.sh guard ...` 啟動安全 hook。找不到 sh 時指令 exit 127，
Claude Code 對 PreToolUse 視為放行，安全 hook 會靜默失效。

全域設定啟用 OS 沙箱（sandbox.enabled）時另外檢查：
- Linux / WSL2 缺少 bubblewrap（bwrap）或 socat：沙箱無法啟用
- 專案的 git remote 是 SSH：沙箱中 SSH 會失效，建議改用 HTTPS

有問題時才輸出警告（SessionStart 的 stdout 會加進對話），其他情況不輸出。永遠 exit 0，不影響 session 啟動。
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def project_dir():
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env:
        return Path(env)
    try:
        data = json.load(sys.stdin)
        if isinstance(data, dict) and isinstance(data.get("cwd"), str):
            return Path(data["cwd"])
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        pass
    return Path.cwd()


def claude_home():
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(env).expanduser() if env else Path.home() / ".claude"


def sandbox_enabled():
    try:
        settings = json.loads((claude_home() / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    sandbox = settings.get("sandbox") if isinstance(settings, dict) else None
    return isinstance(sandbox, dict) and sandbox.get("enabled") is True


def ssh_remotes(project):
    if shutil.which("git") is None:
        return []
    try:
        r = subprocess.run(
            ["git", "--no-optional-locks", "config", "--get-regexp", r"^remote\..*\.url$"],
            cwd=project,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    urls = [line.split(None, 1)[1] for line in r.stdout.splitlines() if " " in line]
    return [u for u in urls if u.startswith("ssh://") or ("@" in u and ":" in u and "://" not in u)]


def sandbox_warnings(project):
    warnings = []
    if sys.platform.startswith("linux"):
        missing = [tool for tool in ("bwrap", "socat") if shutil.which(tool) is None]
        if missing:
            warnings.append(
                f"警告：已啟用 OS 沙箱，但找不到 {'、'.join(missing)}，沙箱無法啟用"
                "（Debian / Ubuntu：sudo apt-get install bubblewrap socat）。請提醒使用者先安裝。"
            )
    if ssh_remotes(project):
        warnings.append(
            "提醒：這個專案的 git remote 使用 SSH，沙箱中的 SSH 連線會失效；"
            "需要 push / fetch 時建議改用 HTTPS remote。"
        )
    return warnings


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    project = project_dir()
    launcher = project / ".claude" / "hooks" / "run_hook.sh"
    if launcher.is_file() and shutil.which("sh") is None:
        print(
            "警告：這個專案的安全 hook 需要 sh（Windows 請安裝 Git for Windows 並把 Git\\usr\\bin 加入 PATH），"
            "目前找不到 sh，block_dangerous_bash / protect_files 不會生效。請提醒使用者先處理再繼續。"
        )
    if sandbox_enabled():
        for line in sandbox_warnings(project):
            print(line)
    return 0


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 檢查失敗不應阻擋 session
        print(f"check_env.py 執行錯誤：{exc!r}", file=sys.stderr)
    sys.exit(0)
