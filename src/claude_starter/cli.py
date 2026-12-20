#!/usr/bin/env python3
"""claude-starter：將 core/ 與指定技術棧組合後複製到目標專案。

用法（在新專案資料夾中執行）：
    claude-starter --list
    claude-starter [--stack <stack>] [--target <dir>] [--force]
"""

import argparse
import json
import re
import shutil
import sys
from pathlib import Path


def _templates_root() -> Path:
    """安裝後的模板在套件內的 templates/；在 repo 中開發時直接用 repo 根目錄。"""
    packaged = Path(__file__).resolve().parent / "templates"
    if (packaged / "core").is_dir():
        return packaged
    return Path(__file__).resolve().parents[2]


ROOT = _templates_root()
CORE = ROOT / "core"
STACKS = ROOT / "stacks"
MARKER = "<!-- @@STACK@@ -->"
# 與 core/.github/scripts/review_plan.py 的 SCOPE_BLOCK 相同
SCOPE_BLOCK = re.compile(r"^```review-scope[ \t]*\r?\n(.*?)^```", re.MULTILINE | re.DOTALL)
DEFAULT_STACK = "python-fastapi"
# 選用 hook：預設不複製；指定時複製腳本並註冊到 .claude/settings.local.json（不進 git）
OPTIONAL_HOOKS = {
    "notify": ("notify.py", "Notification"),
    "session-start": ("session_start.py", "SessionStart"),
}
LOCAL_EXAMPLE = ".claude/settings.local.json.example"
# stack 中複製到 .claude/<sub>/ 的子資料夾，與複製到專案根目錄的子資料夾（stack 名稱 → 目標路徑）
CLAUDE_SUBDIRS = ("hooks", "skills", "agents", "rules")
ROOT_SUBDIRS = {"scripts": "scripts", "github": ".github", "docs": "docs"}
CODEOWNERS = ".github/CODEOWNERS"
# 作業系統產生的雜物，不複製到目標專案
JUNK_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini"}


def available_stacks():
    return sorted(p.name for p in STACKS.iterdir() if p.is_dir() and not p.name.startswith("_"))


def copy_tree(src: Path, dst: Path, force: bool, skip=()):
    copied, skipped = [], []
    for path in sorted(src.rglob("*")):
        rel = path.relative_to(src)
        if (
            path.is_dir()
            or rel.as_posix() in skip
            or path.name == ".gitkeep"
            or path.name in JUNK_NAMES
            or "__pycache__" in rel.parts
            or path.suffix == ".pyc"
        ):
            continue
        target = dst / rel
        if target.exists() and not force:
            skipped.append(rel.as_posix())
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        copied.append(rel.as_posix())
    return copied, skipped


def merge_settings(base: dict, extra: dict) -> dict:
    result = json.loads(json.dumps(base))
    for key, value in extra.items():
        if key == "permissions":
            perms = result.setdefault("permissions", {})
            for kind, rules in value.items():
                if isinstance(rules, list):
                    current = perms.setdefault(kind, [])
                    current.extend(r for r in rules if r not in current)
                else:
                    perms[kind] = rules
        elif key == "hooks":
            hooks = result.setdefault("hooks", {})
            for event, entries in value.items():
                current = hooks.setdefault(event, [])
                # 與既有 entry 完全相同就略過，避免同一個 hook 被註冊兩次
                current.extend(json.loads(json.dumps(e)) for e in entries if e not in current)
        elif key.startswith("_"):
            continue
        else:
            result[key] = value
    return result


# 產生的格式：sh "$CLAUDE_PROJECT_DIR"/.claude/hooks/run_hook.sh guard <script>
# 舊格式：python3 -X utf8 "$CLAUDE_PROJECT_DIR"/.claude/hooks/<script>
HOOK_SCRIPT = re.compile(r"\.claude/hooks/(?:run_hook\.sh\s+\w+\s+)?([\w.-]+\.py)")


def _hook_items(settings: dict):
    """逐一產生 (event, matcher, hook 項目)；忽略格式不符的部分。"""
    hooks = settings.get("hooks")
    if not isinstance(hooks, dict):
        return
    for event, entries in hooks.items():
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("hooks"), list):
                continue
            for item in entry["hooks"]:
                yield event, entry.get("matcher"), item


def _item_script(item):
    command = item.get("command") if isinstance(item, dict) else None
    if not isinstance(command, str):
        return None
    match = HOOK_SCRIPT.search(command)
    return match.group(1) if match else None


def hook_scripts(settings: dict) -> set:
    """settings 中所有 hook 指令引用的 `.claude/hooks/<name>.py` 檔名（run_hook.sh 本身不算）。"""
    scripts = {_item_script(item) for _, _, item in _hook_items(settings)}
    scripts.discard(None)
    return scripts


def merge_into_existing(existing: dict, template: dict, managed_scripts) -> dict:
    """把模板 settings 合併進既有 settings，既有內容優先保留。

    - permissions：清單取聯集，保持既有順序，模板新增的項目接在後面；純量保留既有值
    - hooks：引用 managed_scripts 的舊 hook 項目，若與模板同 event、同 matcher 的項目不同，
      就移除該項目（hooks 清空的 entry、entry 清空的 event 一併移除），再加入模板版本；
      已存在的項目不重複加入，所以重複執行結果相同
    - 其他鍵（`_` 開頭除外）：既有設定沒有時才加入
    """
    result = json.loads(json.dumps(existing))
    template_items = [
        (event, matcher, item)
        for event, matcher, item in _hook_items(template)
        if not str(event).startswith("_")
    ]

    hooks = result.get("hooks")
    if isinstance(hooks, dict):
        for event in list(hooks):
            entries = hooks[event]
            if not isinstance(entries, list):
                continue
            kept_entries = []
            for entry in entries:
                if not isinstance(entry, dict) or not isinstance(entry.get("hooks"), list):
                    kept_entries.append(entry)
                    continue
                matcher = entry.get("matcher")
                entry["hooks"] = [
                    item
                    for item in entry["hooks"]
                    if _item_script(item) not in managed_scripts
                    or (event, matcher, item) in template_items
                ]
                if entry["hooks"]:
                    kept_entries.append(entry)
            if kept_entries:
                hooks[event] = kept_entries
            else:
                del hooks[event]

    for key, value in template.items():
        if key.startswith("_"):
            continue
        if key == "permissions" and isinstance(value, dict):
            perms = result.setdefault("permissions", {})
            for kind, rules in value.items():
                if isinstance(rules, list) and isinstance(perms.get(kind, []), list):
                    current = perms.setdefault(kind, [])
                    current.extend(r for r in rules if r not in current)
                else:
                    perms.setdefault(kind, rules)
        elif key == "hooks" and isinstance(value, dict):
            hooks = result.setdefault("hooks", {})
            for event, entries in value.items():
                current = hooks.setdefault(event, [])
                for entry in entries:
                    present = [
                        item
                        for e in current
                        if isinstance(e, dict) and e.get("matcher") == entry.get("matcher")
                        for item in (e.get("hooks") or [])
                    ]
                    missing = [item for item in entry["hooks"] if item not in present]
                    if missing:
                        new_entry = json.loads(json.dumps(entry))
                        new_entry["hooks"] = missing
                        current.append(new_entry)
        elif key not in result:
            result[key] = json.loads(json.dumps(value))
    return result


def _outside_fence(lines):
    """回傳每一行是否在 code fence（``` 或 ~~~）之外；fence 標記行本身視為 fence 內。"""
    flags, fence = [], None
    for line in lines:
        mark = line.lstrip()[:3]
        if fence is None and mark in ("```", "~~~"):
            fence = mark
            flags.append(False)
        elif fence is not None and mark == fence:
            fence = None
            flags.append(False)
        else:
            flags.append(fence is None)
    return flags


def _is_heading(line: str, outside: bool) -> bool:
    return outside and line.startswith("## ")


def split_sections(text: str):
    """切成 [(標題行, 內容行)]，只認 code fence 外的 `## ` 二級標題；第一個標題之前的內容丟棄。"""
    lines = text.splitlines()
    sections, heading, body = [], None, []
    for line, outside in zip(lines, _outside_fence(lines)):
        if _is_heading(line, outside):
            if heading is not None:
                sections.append((heading, body))
            heading, body = line.strip(), []
        elif heading is not None:
            body.append(line)
    if heading is not None:
        sections.append((heading, body))
    return sections


def merge_claude_md(base: str, stack: str) -> str:
    """stack 中與 base 同名的 `##` 段落取代 base 內容，其餘段落插入 MARKER 位置。

    - 只認 code fence 外的標題與 MARKER
    - base 有重複標題時只取代第一個
    - 多個 MARKER 時插入第一個位置，其餘移除；沒有 MARKER 時附加在檔尾
    """
    lines = base.splitlines()
    extra = []
    for heading, body in split_sections(stack):
        body = "\n".join(body).strip("\n").splitlines()
        outside = _outside_fence(lines)
        start = next(
            (i for i, line in enumerate(lines) if outside[i] and line.strip() == heading), None
        )
        if start is None:
            extra += [heading, *body, ""]
            continue
        start += 1
        end = start
        while end < len(lines) and not (
            _is_heading(lines[end], outside[end]) or (outside[end] and lines[end] == MARKER)
        ):
            end += 1
        lines[start:end] = [*body, ""]
    outside = _outside_fence(lines)
    markers = [i for i, line in enumerate(lines) if outside[i] and line == MARKER]
    if markers:
        for i in reversed(markers[1:]):
            del lines[i]
        lines[markers[0] : markers[0] + 1] = extra
    elif extra:
        lines += ["", *extra]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).rstrip() + "\n"


def inject_review_scope(review_md: str, scope_file: Path) -> str:
    """用 stack 的 review-scope.txt（去掉註解與空行）取代 REVIEW.md 的 review-scope 區塊內容。

    只處理第一個 review-scope 區塊（與 review_plan.py 讀取行為一致）；scope 檔不存在、
    沒有有效規則或 REVIEW.md 沒有區塊時，原文回傳。
    """
    if not scope_file.exists() or not SCOPE_BLOCK.search(review_md):
        return review_md
    rules = [
        line.strip()
        for line in scope_file.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    if not rules:
        return review_md
    block = "```review-scope\n" + "\n".join(rules) + "\n```"
    return SCOPE_BLOCK.sub(lambda _: block, review_md, count=1)


def compose_codeowners(core_text: str, stack_file: Path) -> str:
    """core 的 CODEOWNERS 後面接上 stack 的 codeowners.txt（去掉註解與空行）。"""
    if not stack_file.exists():
        return core_text
    rules = [
        line.rstrip()
        for line in stack_file.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    if not rules:
        return core_text
    return core_text.rstrip("\n") + "\n" + "\n".join(rules) + "\n"


def _gitignore_paragraphs(text: str):
    """切成 [(註解, 規則)]：空行或「規則之後出現的註解」開始新段落。"""
    paragraphs, comments, rules = [], [], []
    for line in text.splitlines():
        if not line.strip() or (line.startswith("#") and rules):
            if comments or rules:
                paragraphs.append((comments, rules))
            comments, rules = [], []
        if line.startswith("#"):
            comments.append(line)
        elif line.strip():
            rules.append(line)
    if comments or rules:
        paragraphs.append((comments, rules))
    return paragraphs


def merge_gitignore(target: Path, sources):
    """把各來源檔中目標專案還沒有的規則，連同所屬註解一起追加到 .gitignore。

    - 以段落為單位：段落中有新規則時，段落註解跟著第一條新規則加入（目標已有的註解不重複）
    - gitignore 後面的規則會覆蓋前面：新規則之後的 negation（`!`）即使目標已有也再加一次，
      避免例如 `.env.*` 被補在既有的 `!.env.example` 之後而讓例外失效
    - 沒有新規則時不寫檔，重複執行結果相同
    """
    gitignore = target / ".gitignore"
    lines = gitignore.read_text(encoding="utf-8").splitlines() if gitignore.exists() else []
    added = 0
    for src in sources:
        if not src.exists():
            continue
        block = []
        for comments, rules in _gitignore_paragraphs(src.read_text(encoding="utf-8")):
            new = [r for r in dict.fromkeys(rules) if r not in lines and r not in block]
            if not new:
                continue
            after_first = rules[rules.index(new[0]) :]
            to_add = [r for r in dict.fromkeys(after_first) if r in new or r.startswith("!")]
            header = [c for c in comments if c not in lines and c not in block]
            if block:
                block.append("")
            block.extend(header)
            block.extend(to_add)
            added += len(new)
        if block:
            if lines and lines[-1].strip():
                lines.append("")
            lines.extend(block)
    if added:
        gitignore.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"  更新：.gitignore（新增 {added} 條規則）")


def write_if_allowed(path: Path, content: str, force: bool, label: str):
    if path.exists() and not force:
        print(f"  略過（已存在）：{label}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    print(f"  產生：{label}")


def read_settings(path: Path):
    """讀取 settings JSON；回傳 (dict 或 None, 問題描述或 None)。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return None, str(exc)
    if not isinstance(data, dict):
        return None, "最上層不是 JSON object"
    for key in ("permissions", "hooks"):
        if key in data and not isinstance(data[key], dict):
            return None, f"{key} 不是 JSON object"
    return data, None


def write_json(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _permission_count(settings: dict) -> int:
    perms = settings.get("permissions") or {}
    return sum(len(v) for v in perms.values() if isinstance(v, list))


def use_utf8_stdio():
    """Windows 上輸出被導向（pipe、檔案）時預設是 cp950，中文會變亂碼；統一改成 UTF-8。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def print_stacks():
    print("可用技術棧：")
    for name in available_stacks():
        print(f"  - {name}{'（預設）' if name == DEFAULT_STACK else ''}")


def optional_local_settings(selected) -> dict:
    """從 settings.local.json.example 取出指定選用 hook 的註冊段落。"""
    example = json.loads((CORE / LOCAL_EXAMPLE).read_text(encoding="utf-8"))
    events = {OPTIONAL_HOOKS[name][1] for name in selected}
    return {"hooks": {e: v for e, v in example.get("hooks", {}).items() if e in events}}


def install_optional_hooks(target: Path, selected, force: bool):
    for name in selected:
        script = OPTIONAL_HOOKS[name][0]
        dst = target / ".claude" / "hooks" / script
        if dst.exists() and not force:
            print(f"  略過（已存在）：.claude/hooks/{script}")
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(CORE / ".claude" / "hooks" / script, dst)
            print(f"  複製：.claude/hooks/{script}")
    local_path = target / ".claude" / "settings.local.json"
    current = json.loads(local_path.read_text(encoding="utf-8")) if local_path.exists() else {}
    merged = merge_settings(current, optional_local_settings(selected))
    if merged != current:
        local_path.write_text(
            json.dumps(merged, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print("  更新：.claude/settings.local.json（註冊選用 hooks，不進 git）")


def apply(stack: str, target_dir: str, force: bool, optional=()) -> int:
    """把 core + stack 套用到 target_dir；回傳 exit code。"""
    # 只接受 available_stacks() 的名稱，避免 `--stack ../xxx` 跳出 stacks/
    if stack not in available_stacks():
        print(f"找不到技術棧：{stack}。可用：{', '.join(available_stacks())}")
        return 1
    stack_dir = STACKS / stack

    target = Path(target_dir).expanduser().resolve()
    if target.exists() and not target.is_dir():
        print(f"目標路徑不是資料夾：{target}", file=sys.stderr)
        return 1

    # 寫入任何檔案前先確認既有 settings.json 可以合併，避免「hook 已複製、未註冊」的半套狀態
    settings_path = target / ".claude" / "settings.json"
    existing = None
    if settings_path.exists():
        existing, problem = read_settings(settings_path)
        if problem:
            print(
                f"既有 .claude/settings.json 無法解析（{problem}），未做任何修改；請修正或手動合併",
                file=sys.stderr,
            )
            return 1
    target.mkdir(parents=True, exist_ok=True)
    print(f"套用 core + {stack} → {target}")

    # 1. 複製 core（CLAUDE.base.md、REVIEW.md、settings.json、.gitignore 另外處理）
    copied, skipped = copy_tree(
        CORE,
        target,
        force,
        skip={"CLAUDE.base.md", "REVIEW.md", ".claude/settings.json", ".gitignore", CODEOWNERS}
        | {f".claude/hooks/{script}" for script, _ in OPTIONAL_HOOKS.values()},
    )
    for f in copied:
        print(f"  複製：{f}")
    for f in skipped:
        print(f"  略過（已存在）：{f}")

    # 2. 組合 CLAUDE.md：stack 的同名段落取代 base 佔位，其餘插入 @@STACK@@
    base = (CORE / "CLAUDE.base.md").read_text(encoding="utf-8")
    stack_md_path = stack_dir / "CLAUDE.stack.md"
    stack_md = stack_md_path.read_text(encoding="utf-8") if stack_md_path.exists() else ""
    claude_md_existed = (target / "CLAUDE.md").exists()
    write_if_allowed(target / "CLAUDE.md", merge_claude_md(base, stack_md), force, "CLAUDE.md")
    if claude_md_existed and not force:
        print("    既有 CLAUDE.md 未修改，新增的段落請參考 README「升級既有專案」")

    # 2b. REVIEW.md：注入 stack 的 review-scope
    review_md = inject_review_scope(
        (CORE / "REVIEW.md").read_text(encoding="utf-8"), stack_dir / "review-scope.txt"
    )
    write_if_allowed(target / "REVIEW.md", review_md, force, "REVIEW.md")

    # 2c. CODEOWNERS：core 的強制層路徑 + stack 的 codeowners.txt
    if (CORE / CODEOWNERS).exists():
        codeowners = compose_codeowners(
            (CORE / CODEOWNERS).read_text(encoding="utf-8"), stack_dir / "codeowners.txt"
        )
        write_if_allowed(target / CODEOWNERS, codeowners, force, CODEOWNERS)

    # 3. 合併 settings.json
    settings = json.loads((CORE / ".claude" / "settings.json").read_text(encoding="utf-8"))
    stack_settings_path = stack_dir / "settings.stack.json"
    if stack_settings_path.exists():
        settings = merge_settings(
            settings, json.loads(stack_settings_path.read_text(encoding="utf-8"))
        )
    managed = hook_scripts(settings)
    if existing is None:
        final_settings = settings
        write_json(settings_path, settings)
        print("  產生：.claude/settings.json")
    else:
        final_settings = merge_into_existing(existing, settings, managed)
        if final_settings == existing:
            print("  已是最新：.claude/settings.json")
        else:
            write_json(settings_path, final_settings)
            rules = _permission_count(final_settings) - _permission_count(existing)
            before = list(_hook_items(existing))
            added = sum(1 for h in _hook_items(final_settings) if h not in before)
            print(f"  合併：.claude/settings.json（新增 {rules} 條權限、{added} 個 hook）")

    # 3b. 選用 hooks（--with-notify、--with-session-start）
    if optional:
        install_optional_hooks(target, optional, force)

    # 4. 複製 stack 的 hooks / skills / agents / rules（rules 為路徑範圍規則，放到 .claude/rules/）
    destinations = [(sub, f".claude/{sub}") for sub in CLAUDE_SUBDIRS]
    destinations += list(ROOT_SUBDIRS.items())
    for sub, dest in destinations:
        src = stack_dir / sub
        if src.is_dir():
            c, s = copy_tree(src, target / dest, force)
            for f in c:
                print(f"  複製：{dest}/{f}")
            for f in s:
                print(f"  略過（已存在）：{dest}/{f}")

    # hooks 與 scripts/*.sh 設為可執行
    hooks_dir = target / ".claude" / "hooks"
    executables = list(hooks_dir.glob("*.py")) if hooks_dir.is_dir() else []
    scripts_dir = target / "scripts"
    if scripts_dir.is_dir() and (stack_dir / "scripts").is_dir():
        executables += [scripts_dir / p.name for p in (stack_dir / "scripts").glob("*.sh")]
    for h in executables:
        if h.is_file():
            h.chmod(h.stat().st_mode | 0o111)

    # 5. .gitignore：合併 core 與 stack 的規則，只追加目標專案缺少的行
    merge_gitignore(target, [CORE / ".gitignore", stack_dir / "gitignore"])
    if optional:
        ignored = (target / ".gitignore").read_text(encoding="utf-8").splitlines()
        if ".claude/settings.local.json" not in ignored:
            print(
                "  警告：.gitignore 沒有 .claude/settings.local.json，請手動加入", file=sys.stderr
            )

    # 6. 安全網：模板會註冊、而且已複製到 .claude/hooks/ 的腳本，都要在最終設定中被引用
    local_path = target / ".claude" / "settings.local.json"
    local_settings = read_settings(local_path)[0] if local_path.exists() else None
    registered = hook_scripts(final_settings) | hook_scripts(local_settings or {})
    copied_hooks = {p.name for p in hooks_dir.glob("*.py")} if hooks_dir.is_dir() else set()
    missing = sorted((copied_hooks & managed) - registered)
    if missing:
        print(f"警告：以下 hook 已複製但未註冊：{', '.join(missing)}", file=sys.stderr)
        return 1

    print("\n完成。接下來：")
    print(
        "  1. 編輯 CLAUDE.md、REVIEW.md、docs/guides/ai-coding-guidelines.md，替換 <...> 佔位內容"
    )
    print(
        "  2. 確認 REVIEW.md 的 review-scope 符合專案目錄；把 .github/CODEOWNERS 的 @<owner> 換成實際帳號"
    )
    print("  3. 在專案中啟動 claude，執行 /init 補充並人工審核")
    print("  4. 執行 /hooks 確認 hooks 已載入")
    print(
        "  5. GitHub：設定 branch ruleset（required checks：check、summary；Require review from Code Owners），"
        "PR review 需在 repo secrets 設定 CLAUDE_CODE_OAUTH_TOKEN"
    )
    return 0


def main(argv=None) -> int:
    use_utf8_stdio()
    parser = argparse.ArgumentParser(
        prog="claude-starter", description="將 Claude Code 協作開發模板套用到專案"
    )
    parser.add_argument(
        "--stack", default=DEFAULT_STACK, help=f"技術棧名稱（預設 {DEFAULT_STACK}）"
    )
    parser.add_argument("--target", default=".", help="目標專案路徑（預設為目前所在資料夾）")
    parser.add_argument(
        "--force",
        action="store_true",
        help="覆蓋已存在的檔案（.claude/settings.json 一律合併，不會覆蓋）",
    )
    parser.add_argument("--list", action="store_true", help="列出可用技術棧")
    parser.add_argument(
        "--with-notify",
        action="store_true",
        help="複製 notify.py 並註冊到 .claude/settings.local.json（不支援 Windows）",
    )
    parser.add_argument(
        "--with-session-start",
        action="store_true",
        help="複製 session_start.py 並註冊到 .claude/settings.local.json",
    )
    args = parser.parse_args(argv)
    if args.list:
        print_stacks()
        return 0
    optional = [
        name
        for name, flag in (("notify", args.with_notify), ("session-start", args.with_session_start))
        if flag
    ]
    return apply(args.stack, args.target, args.force, optional)


if __name__ == "__main__":
    sys.exit(main())
