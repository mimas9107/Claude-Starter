#!/usr/bin/env python3
"""把 user/ 的全域設定（與選用的 workspace 資料夾設定）部署到本機。user/ 是唯一來源。

用法（建議用系統 Python 執行，hook 指令會寫入這個直譯器的絕對路徑）：
    py -3 scripts/install_user.py diff [--workspace <Workspace 路徑>]
    py -3 scripts/install_user.py install [--workspace <Workspace 路徑>] [--yes]

部署內容：
    user/CLAUDE.md        → <claude_home>/CLAUDE.md
    user/hooks/*.py       → <claude_home>/hooks/
    user/settings.json    → <claude_home>/settings.json（合併，不覆寫）
    user/settings.sandbox.json → 同上（只在 macOS / Linux；--no-sandbox 略過）
    user/workspace/**     → <workspace>/**（只有指定 --workspace 時）

settings.json 只合併三件事：permissions.deny（聯集）、autoMode 的 environment / allow / soft_deny /
hard_deny（各自去重聯集，第一項固定為 "$defaults"），以及本工具管理的 hooks（指令含 guard_secrets.py、
check_env.py 的 entry 先移除再加入）。model、theme、statusLine、其他 hooks 等保留不動。
`{{PYTHON}}`、`{{CLAUDE_HOME}}` 在部署時換成絕對路徑（workspace 的 settings.json 也一樣）。

install 寫入前會顯示 diff，並把會被修改的檔案備份到 <claude_home>/backup-<YYYYMMDD-HHMMSS>/；
沒有 --yes 時逐一詢問。部署資訊記在 <claude_home>/claude-starter.json，供 verify.py 檢查漂移。

<claude_home>：環境變數 CLAUDE_CONFIG_DIR，否則 ~/.claude（Windows 為 %USERPROFILE%\\.claude）。
只用標準庫。
"""

import argparse
import datetime as dt
import difflib
import json
import os
import platform as _platform
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
USER = REPO / "user"
STATE_FILE = "claude-starter.json"
# 個人 Workspace 資料夾層的正本；含個人資料夾結構，不進 git（見 .gitignore）
WORKSPACE_SRC = USER / "workspace"
MANAGED_SCRIPTS = ("guard_secrets.py", "check_env.py")
AUTO_MODE_LISTS = ("environment", "allow", "soft_deny", "hard_deny")
DEFAULTS = "$defaults"
SANDBOX_FILE = USER / "settings.sandbox.json"
SANDBOX_PLATFORMS = ("darwin", "linux")


def claude_home() -> Path:
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(env).expanduser() if env else Path.home() / ".claude"


def default_python() -> str:
    """不在 venv 中就用目前直譯器；在 venv 中改用其 base，避免 hook 依賴可被刪除的 .venv。"""
    if sys.prefix != sys.base_prefix:
        return getattr(sys, "_base_executable", sys.executable)
    return sys.executable


def posix(path) -> str:
    return str(path).replace("\\", "/")


def render(text: str, python: str, home: Path) -> str:
    return text.replace("{{PYTHON}}", posix(python)).replace("{{CLAUDE_HOME}}", posix(home))


def _is_managed(entry) -> bool:
    return any(
        script in h.get("command", "") for h in entry.get("hooks", []) for script in MANAGED_SCRIPTS
    )


def merge_auto_mode(result: dict, managed: dict):
    """autoMode 的四個清單各自取去重聯集（既有項目在前），並確保第一項是 "$defaults"。

    少了 "$defaults" 會取代 Anthropic 的內建規則，所以既有清單缺少時也補上。其他 autoMode 鍵保留既有值。
    """
    if not managed:
        return
    auto = result.get("autoMode")
    if not isinstance(auto, dict):
        auto = result["autoMode"] = {}
    for key in AUTO_MODE_LISTS:
        current = auto.get(key) if isinstance(auto.get(key), list) else []
        merged = [DEFAULTS]
        for item in current + list(managed.get(key, [])):
            if item not in merged:
                merged.append(item)
        auto[key] = merged
    for key, value in managed.items():
        if key not in AUTO_MODE_LISTS:
            auto.setdefault(key, value)


SANDBOX_LINUX_TOOLS = ("bwrap", "socat")


def sandbox_unavailable_reason(platform=None):
    """沙箱無法使用的原因；可以使用時回傳 None。

    failIfUnavailable 會讓不支援的環境連 Claude Code 都啟動不了（SessionStart 的 check_env.py 也不會執行），
    所以在部署前就檢查：原生 Windows、WSL1、Linux 缺少 bubblewrap / socat 都不寫入。
    """
    platform = platform or sys.platform
    if not platform.startswith(SANDBOX_PLATFORMS):
        return "原生 Windows 無沙箱；需要隔離時建議改用 WSL2"
    if platform.startswith("linux"):
        release = _platform.release().lower()
        if "microsoft" in release and "wsl2" not in release:
            return "WSL1 不支援沙箱；請改用 WSL2"
        missing = [tool for tool in SANDBOX_LINUX_TOOLS if shutil.which(tool) is None]
        if missing:
            return (
                f"找不到 {'、'.join(missing)}，沙箱無法啟用"
                "（Debian / Ubuntu：sudo apt-get install bubblewrap socat），安裝後重新執行 install"
            )
    return None


def sandbox_supported(platform=None) -> bool:
    """macOS 用 Seatbelt；Linux / WSL2 用 bubblewrap（需 bwrap 與 socat）；原生 Windows、WSL1 沒有沙箱。"""
    return sandbox_unavailable_reason(platform) is None


def _merge_deep(current: dict, managed: dict):
    """純量以 managed 為準；清單取聯集（既有項目在前）；dict 遞迴；current 其他鍵保留。"""
    for key, value in managed.items():
        if isinstance(value, dict):
            if not isinstance(current.get(key), dict):
                current[key] = {}
            _merge_deep(current[key], value)
        elif isinstance(value, list):
            existing = current.get(key) if isinstance(current.get(key), list) else []
            current[key] = existing + [v for v in value if v not in existing]
        else:
            current[key] = value


def merge_sandbox(result: dict, managed: dict):
    if managed:
        _merge_deep(result, {"sandbox": managed})


def sandbox_dirs(managed: dict):
    """沙箱 allowWrite 中位於家目錄的資料夾；Linux / WSL2 上資料夾不存在時寫入會失敗，需先建立。"""
    paths = (managed.get("filesystem") or {}).get("allowWrite") or []
    return [Path(p).expanduser() for p in paths if p.startswith("~/")]


def merge_user_settings(current: dict, managed: dict) -> dict:
    """把 managed（已 render 的 user/settings.json）合併進 current；不動其他鍵。"""
    result = json.loads(json.dumps(current))
    deny = result.setdefault("permissions", {}).setdefault("deny", [])
    deny.extend(r for r in managed.get("permissions", {}).get("deny", []) if r not in deny)
    merge_auto_mode(result, managed.get("autoMode") or {})
    hooks = result.setdefault("hooks", {})
    for event, entries in managed.get("hooks", {}).items():
        kept = [e for e in hooks.get(event, []) if not _is_managed(e)]
        hooks[event] = kept + json.loads(json.dumps(entries))
    merge_sandbox(result, managed.get("sandbox") or {})
    return result


def _dump(data: dict) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def _read(path: Path):
    return path.read_text(encoding="utf-8") if path.is_file() else None


def load_sandbox() -> dict:
    return json.loads(SANDBOX_FILE.read_text(encoding="utf-8")).get("sandbox") or {}


def planned_changes(python: str, home: Path, workspace=None, sandbox=False):
    """回傳 [(目標路徑, 新內容 bytes 或 None 表示建立資料夾, 舊內容 str 或 None)]，只含有差異者。"""
    changes = []

    def add(target: Path, new: str):
        old = _read(target)
        if old != new:
            changes.append((target, new, old))

    add(home / "CLAUDE.md", (USER / "CLAUDE.md").read_text(encoding="utf-8"))
    for hook in sorted((USER / "hooks").glob("*.py")):
        add(home / "hooks" / hook.name, hook.read_text(encoding="utf-8"))

    managed = json.loads(render((USER / "settings.json").read_text(encoding="utf-8"), python, home))
    managed.pop("_comment", None)
    if sandbox:
        managed["sandbox"] = load_sandbox()
        for folder in sandbox_dirs(managed["sandbox"]):
            if not folder.is_dir():
                changes.append((folder, None, None))
    current_text = _read(home / "settings.json")
    current = json.loads(current_text) if current_text else {}
    merged = merge_user_settings(current, managed)
    if merged != current:
        changes.append((home / "settings.json", _dump(merged), current_text))

    if workspace is not None:
        src_root = WORKSPACE_SRC
        for src in sorted(src_root.rglob("*")):
            rel = src.relative_to(src_root)
            target = Path(workspace) / rel
            if src.is_dir():
                continue
            if src.name == ".gitkeep":
                if not target.parent.is_dir():
                    changes.append((target.parent, None, None))
                continue
            add(target, render(src.read_text(encoding="utf-8"), python, home))
    return changes


def show_diff(target: Path, new, old):
    if new is None:
        print(f"== 建立資料夾：{target}")
        return
    label = "新增" if old is None else "修改"
    print(f"== {label}：{target}")
    diff = difflib.unified_diff(
        (old or "").splitlines(keepends=True),
        new.splitlines(keepends=True),
        fromfile="現有",
        tofile="部署後",
    )
    sys.stdout.writelines(diff)
    print()


def confirm(question: str) -> bool:
    try:
        return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def install(changes, home: Path, assume_yes: bool, stamp: str):
    backup = home / f"backup-{stamp}"
    written = []
    for target, new, old in changes:
        show_diff(target, new, old)
        if not assume_yes and not confirm(f"套用到 {target}？"):
            print("  略過")
            continue
        if new is None:
            target.mkdir(parents=True, exist_ok=True)
            written.append(target)
            continue
        if old is not None:
            # 家目錄內的檔案保留相對路徑；其他位置（workspace）以完整路徑去掉磁碟代號存放
            try:
                rel = target.relative_to(home)
            except ValueError:
                # 先 resolve：相對路徑的第一段是真實資料夾名稱，不是磁碟代號
                full = target.resolve()
                rel = Path("workspace") / full.relative_to(full.anchor)
            dest = backup / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, dest)
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "w", encoding="utf-8", newline="\n") as f:
            f.write(new)
        written.append(target)
    return written, backup


def write_state(home: Path, python: str, workspace, sandbox=False):
    path = home / STATE_FILE
    state = json.loads(_read(path) or "{}")
    state.update({"repo": posix(REPO), "python": posix(python), "sandbox": sandbox})
    if workspace is not None:
        state["workspace"] = posix(Path(workspace).resolve())
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(_dump(state))


def read_state(home: Path) -> dict:
    text = _read(home / STATE_FILE)
    return json.loads(text) if text else {}


def drift(home=None):
    """verify.py 用：回傳與已部署版本的差異清單；沒有部署過（無 claude_home 或無 state）回傳 None。"""
    home = home or claude_home()
    state = read_state(home)
    if not home.is_dir() or not state:
        return None
    workspace = state.get("workspace")
    if workspace and not Path(workspace).is_dir():
        workspace = None
    sandbox = state.get("sandbox", sandbox_supported())
    python = state.get("python", default_python())
    return [posix(t) for t, _, _ in planned_changes(python, home, workspace, sandbox)]


def use_utf8_stdio():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def main(argv=None) -> int:
    use_utf8_stdio()
    parser = argparse.ArgumentParser(prog="install_user.py", description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=["diff", "install"])
    parser.add_argument("--workspace", help="一併部署 user/workspace/ 到這個資料夾")
    parser.add_argument("--claude-home", help="預設 CLAUDE_CONFIG_DIR 或 ~/.claude")
    parser.add_argument("--python", help="hook 使用的 Python 絕對路徑（預設為執行本腳本的直譯器）")
    parser.add_argument("--yes", action="store_true", help="不逐一詢問（仍會顯示 diff 並備份）")
    parser.add_argument(
        "--no-sandbox", action="store_true", help="不合併 settings.sandbox.json（OS 沙箱設定）"
    )
    args = parser.parse_args(argv)

    home = Path(args.claude_home).expanduser() if args.claude_home else claude_home()
    state = read_state(home)
    python = args.python or state.get("python") or default_python()
    workspace = args.workspace
    if workspace is not None and not WORKSPACE_SRC.is_dir():
        print(f"找不到 workspace 正本：{WORKSPACE_SRC}（不進 git，需自行建立）", file=sys.stderr)
        return 1
    if workspace is not None and not Path(workspace).is_dir():
        print(f"找不到 workspace 資料夾：{workspace}", file=sys.stderr)
        return 1

    reason = None if args.no_sandbox else sandbox_unavailable_reason()
    sandbox = not args.no_sandbox and reason is None
    print(f"claude_home：{home}\nPython：{posix(python)}")
    if reason:
        print(f"略過 settings.sandbox.json：{reason}")
    if workspace:
        print(f"workspace：{Path(workspace).resolve()}")
    changes = planned_changes(python, home, workspace, sandbox)
    if not changes:
        print("沒有差異。")
        if args.action == "install":
            write_state(home, python, workspace, sandbox)
        return 0

    if args.action == "diff":
        for change in changes:
            show_diff(*change)
        print(f"共 {len(changes)} 項差異；執行 install 套用。")
        return 1

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    written, backup = install(changes, home, args.yes, stamp)
    if written:
        write_state(home, python, workspace, sandbox)
    print(f"\n已寫入 {len(written)} 項。")
    if backup.is_dir():
        print(f"備份：{backup}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
