"""模板結構驗證：JSON 可解析、skill frontmatter、CLAUDE.base.md marker、docs 索引連結。"""

import json
import os
import re
import sys

import pytest
from conftest import REPO, cli

JSON_FILES = sorted(
    [p for p in (REPO / "core").rglob("*.json")]
    + list((REPO / "stacks").glob("*/settings.stack.json"))
)
SKILL_DIRS = sorted(p for p in (REPO / "core").glob(".claude/skills/*") if p.is_dir()) + sorted(
    p for p in REPO.glob("stacks/*/skills/*") if p.is_dir()
)


def frontmatter(text: str) -> dict:
    m = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    assert m, "缺少 frontmatter"
    fields = {}
    for line in m.group(1).splitlines():
        if ":" in line and not line.startswith(" "):
            key, value = line.split(":", 1)
            fields[key.strip()] = value.strip()
    return fields


@pytest.mark.parametrize("path", JSON_FILES, ids=lambda p: p.relative_to(REPO).as_posix())
def test_json_parses(path):
    json.loads(path.read_text(encoding="utf-8"))


def test_found_skills():
    assert len(SKILL_DIRS) >= 4


@pytest.mark.parametrize("skill_dir", SKILL_DIRS, ids=lambda p: p.relative_to(REPO).as_posix())
def test_skill_frontmatter(skill_dir):
    skill = skill_dir / "SKILL.md"
    assert skill.is_file()
    fields = frontmatter(skill.read_text(encoding="utf-8"))
    assert fields.get("name") == skill_dir.name
    assert fields.get("description")


def test_claude_base():
    text = (REPO / "core" / "CLAUDE.base.md").read_text(encoding="utf-8")
    assert text.splitlines().count(cli.MARKER) == 1
    assert len(text.splitlines()) <= 100


LINK = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")


@pytest.mark.parametrize("index", ["core/docs/README.md"])
def test_docs_index_links_resolve(index):
    path = REPO / index
    links = [l for l in LINK.findall(path.read_text(encoding="utf-8")) if "://" not in l]
    assert links
    missing = [l for l in links if not (path.parent / l).exists()]
    assert not missing, missing


SECURITY_DOCS = ["security-model.md", "permission-policy.md", "sandbox-policy.md"]


def test_security_docs_indexed():
    index = (REPO / "core" / "docs" / "README.md").read_text(encoding="utf-8")
    for name in SECURITY_DOCS:
        assert (REPO / "core" / "docs" / "security" / name).is_file(), name
        assert f"](security/{name})" in index, name


def test_security_layers_table():
    text = (REPO / "core" / "docs" / "security" / "security-model.md").read_text(encoding="utf-8")
    assert "不應單獨依賴" in text
    for layer in ("Instructions / Rules", "Tool Allowlist", "Permission", "Hook", "Sandbox", "CI"):
        assert f"| {layer} |" in text, layer


def test_hooks_readme_limitations():
    from hooks.test_block_dangerous_bash import KNOWN_GAPS

    text = (REPO / "core" / ".claude" / "hooks" / "README.md").read_text(encoding="utf-8")
    assert "heuristic guard，不是 sandbox" in text
    for gap in KNOWN_GAPS:
        assert f"`{gap}`" in text, gap


def test_sandbox_example_is_valid_json():
    text = (REPO / "core" / "docs" / "security" / "sandbox-policy.md").read_text(encoding="utf-8")
    block = re.search(r"```json\n(.*?)```", text, re.DOTALL).group(1)
    assert json.loads(block)["sandbox"]["enabled"] is True


HOOKS_README = REPO / "core" / ".claude" / "hooks" / "README.md"
LAUNCHER = 'sh "$CLAUDE_PROJECT_DIR"/.claude/hooks/run_hook.sh '
SETTINGS_FILES = [
    REPO / "core" / ".claude" / "settings.json",
    *sorted((REPO / "stacks").glob("*/settings.stack.json")),
]


@pytest.mark.parametrize("path", SETTINGS_FILES, ids=lambda p: p.parent.name)
def test_hook_commands_use_launcher(path):
    settings = json.loads(path.read_text(encoding="utf-8"))
    for event, entries in settings.get("hooks", {}).items():
        mode = "guard" if event == "PreToolUse" else "soft"
        for entry in entries:
            for h in entry["hooks"]:
                assert h["command"].startswith(f"{LAUNCHER}{mode} "), (event, h["command"])
                assert "python" not in h["command"]


def test_launcher_docs():
    text = HOOKS_README.read_text(encoding="utf-8")
    section = text.split("## 啟動器：run_hook.sh", 1)[1].split("\n## ", 1)[0]
    for item in (
        "guard",
        "soft",
        "CLAUDE_STARTER_PYTHON",
        "### 舊專案升級",
        ".gitattributes",
        "exit 127",
    ):
        assert item in section, item
    assert "Windows 上把 `python3` 改成 `python`" not in text


LOCAL_EXAMPLE = REPO / "core" / ".claude" / "settings.local.json.example"


def _optional_hooks_example():
    return json.loads(LOCAL_EXAMPLE.read_text(encoding="utf-8"))


def test_optional_hooks_example():
    hooks = _optional_hooks_example()["hooks"]
    assert set(hooks) == {"SessionStart", "Notification"}
    for entries in hooks.values():
        for entry in entries:
            for h in entry["hooks"]:
                assert h["command"].startswith(LAUNCHER + "soft "), h["command"]
                script = h["command"].rsplit(" ", 1)[1]
                assert (REPO / "core" / ".claude" / "hooks" / script).is_file(), script


def test_optional_hooks_docs():
    text = HOOKS_README.read_text(encoding="utf-8").split("## 可選 hooks", 1)[1]
    for item in (
        ".claude/settings.local.json",
        "disableAllHooks",
        "Windows 不支援通知",
        "通知不含任務內容",
        "--with-notify",
        "--with-session-start",
        "預設不複製",
    ):
        assert item in text, item


def test_root_docs_index_links_resolve():
    path = REPO / "docs" / "README.md"
    links = [link for link in LINK.findall(path.read_text(encoding="utf-8")) if "://" not in link]
    assert len(links) >= 8
    missing = [link for link in links if not (path.parent / link).exists()]
    assert not missing, missing


# Claude Code 內建 / bundled 指令名稱（code.claude.com/docs/en/commands、/skills，2026-11-29 查證）。
# ship / ship-local / steward 的自訂版本一律不載入；其他同名者的 alias 仍指向內建，行為不可靠。
BUILTIN_NAMES = {
    "ship",
    "ship-local",
    "steward",
    "review",
    "code-review",
    "plan",
    "verify",
    "init",
    "security-review",
    "simplify",
}


def test_skill_names_do_not_shadow_builtins():
    clashes = [p.relative_to(REPO).as_posix() for p in SKILL_DIRS if p.name in BUILTIN_NAMES]
    assert not clashes, clashes


STACK_DIRS = sorted(p for p in (REPO / "stacks").iterdir() if p.is_dir())


@pytest.mark.parametrize("stack", STACK_DIRS, ids=lambda p: p.name)
def test_stack_check_script(stack):
    """每個 stack 提供 scripts/check.sh：Quality Gate 唯一入口，必須是 LF 且可執行。"""
    script = stack / "scripts" / "check.sh"
    assert script.is_file()
    data = script.read_bytes()
    assert data.startswith(b"#!/bin/sh\n")
    assert b"\r" not in data
    assert "*.sh text eol=lf" in (stack / "scripts" / ".gitattributes").read_text(encoding="utf-8")
    if sys.platform != "win32":
        assert os.stat(script).st_mode & 0o100


def test_template_check_script_blocks():
    text = (REPO / "stacks" / "_template" / "scripts" / "check.sh").read_text(encoding="utf-8")
    assert "BLOCKED" in text and "exit 1" in text


def test_stop_hook_registered():
    settings = json.loads((REPO / "core" / ".claude" / "settings.json").read_text(encoding="utf-8"))
    hooks = [h for e in settings["hooks"]["Stop"] for h in e["hooks"]]
    assert [h["command"].rsplit(" ", 2)[1:] for h in hooks] == [["soft", "stop_check.py"]]
    assert hooks[0]["timeout"] >= 600
    assert "Bash(sh scripts/check.sh)" in settings["permissions"]["allow"]
    assert _optional_hooks_example()["env"] == {"CLAUDE_STARTER_STOP_CHECK": "1"}


ENFORCEMENT_DENY = [
    "Edit(/.claude/hooks/**)",
    "Edit(/.claude/settings.json)",
    "Edit(/.claude/settings.local.json)",
    "Edit(/scripts/check.sh)",
    "Edit(/.github/workflows/**)",
    "Edit(/.github/CODEOWNERS)",
]


def test_enforcement_files_denied():
    """定義「什麼算通過」的檔案：Claude 不可用檔案工具修改（開頭 / 錨定專案根目錄）。"""
    settings = json.loads((REPO / "core" / ".claude" / "settings.json").read_text(encoding="utf-8"))
    deny = settings["permissions"]["deny"]
    for rule in ENFORCEMENT_DENY:
        assert rule in deny, rule


def test_codeowners_covers_enforcement_layer():
    text = (REPO / "core" / ".github" / "CODEOWNERS").read_text(encoding="utf-8")
    paths = [line.split()[0] for line in text.splitlines() if line and not line.startswith("#")]
    for required in ("/.github/", "/.claude/", "/scripts/check.sh", "/tests/acceptance/"):
        assert required in paths, required
    assert all(
        line.split()[1] == "@<owner>" for line in text.splitlines() if line and line[0] == "/"
    )


@pytest.mark.parametrize("stack", STACK_DIRS, ids=lambda p: p.name)
def test_stack_codeowners(stack):
    text = (stack / "codeowners.txt").read_text(encoding="utf-8")
    rules = [line for line in text.splitlines() if line.strip() and not line.startswith("#")]
    assert all(line.startswith("/") and line.split()[1] == "@<owner>" for line in rules), rules


DISCARD_DENY = [
    "Bash(git * --hard*)",
    "Bash(git checkout -- *)",
    "Bash(git restore *)",
    "Bash(git stash drop *)",
    "Bash(git stash clear*)",
    "Bash(git clean *)",
    "Bash(gh pr merge *)",
    "Bash(gh api *merge*)",
]


def test_discard_and_merge_denied():
    """丟棄未 commit 變更、合併 PR：permission deny 不依賴 hook 的指令解析。"""
    settings = json.loads((REPO / "core" / ".claude" / "settings.json").read_text(encoding="utf-8"))
    deny = settings["permissions"]["deny"]
    for rule in DISCARD_DENY:
        assert rule in deny, rule
    assert not [r for r in settings["permissions"]["ask"] if r.startswith("Bash(git restore")]


def test_ship_pr_does_not_need_denied_git_commands():
    text = (REPO / "core" / ".claude" / "skills" / "ship-pr" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    for word in ("git restore", "git checkout --", "git stash", "gh pr merge"):
        assert word not in text, word
