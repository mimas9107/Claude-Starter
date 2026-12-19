import json
import os
import sys
from pathlib import Path

import pytest
from conftest import REPO, cli, write

REAL_FILES = [
    "CLAUDE.md",
    "REVIEW.md",
    ".gitignore",
    ".claude/settings.json",
    ".claude/hooks/block_dangerous_bash.py",
    ".claude/hooks/protect_files.py",
    ".claude/hooks/ruff_format.py",
    ".claude/hooks/stop_check.py",
    "scripts/check.sh",
    ".github/workflows/ci.yml",
    ".github/workflows/claude-code-review.yml",
    ".github/CODEOWNERS",
    ".claude/skills/verify-app/SKILL.md",
    "docs/agents/project-instructions.md",
    "docs/guides/cloud-environment.md",
    ".claude/settings.local.json.example",
    ".claude/skills/plan-feature/SKILL.md",
    ".claude/skills/progress/SKILL.md",
    ".claude/skills/review-changes/SKILL.md",
    ".claude/skills/ship-pr/SKILL.md",
    ".claude/agents/verifier.md",
    ".claude/agents/architect.md",
    ".claude/agents/security-reviewer.md",
    "docs/agents/agent-task-contract.md",
    "docs/agents/delegation-guidelines.md",
    "docs/integrations/mcp/overview.md",
    "docs/integrations/mcp/examples/documentation.json",
]


def tree(root: Path):
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


@pytest.fixture
def real_target(tmp_path):
    target = tmp_path / "proj"
    assert cli.main(["--target", str(target)]) == 0
    return target


def hook_commands(settings):
    for entries in settings["hooks"].values():
        for entry in entries:
            for h in entry["hooks"]:
                yield entry.get("matcher"), h


LAUNCHER = 'sh "$CLAUDE_PROJECT_DIR"/.claude/hooks/run_hook.sh '


def hook_script(h):
    """`sh .../run_hook.sh <mode> <script>` → script 名稱。"""
    assert h["command"].startswith(LAUNCHER), h["command"]
    return h["command"].rsplit(" ", 1)[1]


# ---- 真實模板 ----


def test_list(capsys):
    assert cli.main(["--list"]) == 0
    out = capsys.readouterr().out
    assert "python-fastapi（預設）" in out
    assert "_template" not in out


def test_apply_default_stack_real_templates(real_target):
    for rel in REAL_FILES:
        assert (real_target / rel).is_file(), rel


def test_generated_settings_valid(real_target):
    settings = json.loads((real_target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert len(settings["hooks"]["PreToolUse"]) == 2
    assert len(settings["hooks"]["PostToolUse"]) == 1
    assert (real_target / ".claude" / "hooks" / "run_hook.sh").is_file()
    for _, h in hook_commands(settings):
        script = hook_script(h)
        assert (real_target / ".claude" / "hooks" / script).is_file(), script
    matchers = {hook_script(h): m for m, h in hook_commands(settings)}
    assert set(matchers["protect_files.py"].split("|")) == {
        "Read",
        "Edit",
        "MultiEdit",
        "Write",
        "Grep",
    }
    ruff = [h for _, h in hook_commands(settings) if h["command"].endswith("ruff_format.py")]
    assert len(ruff) == 1 and 0 < ruff[0]["timeout"] <= 60
    deny = settings["permissions"]["deny"]
    for rule in (
        "Bash(git add -A)",
        "Bash(git add .)",
        "Bash(git add --all)",
        "Bash(git commit -a:*)",
    ):
        assert rule in deny, rule
    assert "Bash(uv run alembic downgrade:*)" in deny  # stack deny 也合併進來
    assert "sandbox" not in settings  # sandbox 不預設啟用
    assert not {"SessionStart", "Notification"} & set(settings["hooks"])  # 可選 hooks 不預設註冊
    assert (real_target / ".claude" / "hooks" / "README.md").is_file()
    assert (real_target / "docs" / "security" / "security-model.md").is_file()


def test_generated_markdown(real_target):
    claude_md = (real_target / "CLAUDE.md").read_text(encoding="utf-8")
    assert cli.MARKER not in claude_md
    assert "## 技術棧規則" in claude_md
    review = (real_target / "REVIEW.md").read_text(encoding="utf-8")
    scope = [
        line.strip()
        for line in (REPO / "stacks" / "python-fastapi" / "review-scope.txt")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    block = cli.SCOPE_BLOCK.search(review).group(1).strip().splitlines()
    assert block == scope


def test_reapply_idempotent(real_target):
    before = tree(real_target)
    assert cli.main(["--target", str(real_target)]) == 0
    assert tree(real_target) == before


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX 執行權限")
def test_hooks_executable(real_target):
    hooks = list((real_target / ".claude" / "hooks").glob("*.py"))
    assert hooks
    for h in hooks:
        assert os.stat(h).st_mode & 0o100, h.name


@pytest.mark.parametrize("platform", ["win32", "darwin", "linux"])
def test_hook_commands_platform_independent(tmp_path, monkeypatch, platform):
    monkeypatch.setattr(sys, "platform", platform)
    target = tmp_path / "proj"
    assert cli.main(["--target", str(target)]) == 0
    settings = json.loads((target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    core = json.loads((REPO / "core" / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert settings["hooks"]["PreToolUse"] == core["hooks"]["PreToolUse"]
    for _, h in hook_commands(settings):
        hook_script(h)
        assert "python" not in h["command"], h["command"]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX 執行權限")
def test_check_script_executable(real_target):
    script = real_target / "scripts" / "check.sh"
    assert os.stat(script).st_mode & 0o100
    assert script.read_bytes().count(b"\r") == 0
    assert "*.sh text eol=lf" in (real_target / "scripts" / ".gitattributes").read_text(
        encoding="utf-8"
    )


def test_stop_hook_registered(real_target):
    settings = json.loads((real_target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    commands = [h["command"] for e in settings["hooks"]["Stop"] for h in e["hooks"]]
    assert commands == [LAUNCHER + "soft stop_check.py"]


def test_stack_scripts_not_overwritten(fake_templates, tmp_path):
    write(fake_templates / "stacks" / "demo" / "scripts" / "check.sh", "#!/bin/sh\nexit 0\n")
    target = tmp_path / "proj"
    write(target / "scripts" / "check.sh", "custom\n")
    assert cli.main(["--target", str(target)]) == 0
    assert (target / "scripts" / "check.sh").read_text(encoding="utf-8") == "custom\n"
    assert cli.main(["--target", str(target), "--force"]) == 0
    assert (target / "scripts" / "check.sh").read_text(encoding="utf-8") == "#!/bin/sh\nexit 0\n"


def test_codeowners_composed(real_target):
    text = (real_target / ".github" / "CODEOWNERS").read_text(encoding="utf-8")
    core = (REPO / "core" / ".github" / "CODEOWNERS").read_text(encoding="utf-8")
    assert text.startswith(core)
    assert text.rstrip().endswith("/pyproject.toml      @<owner>")
    assert "接在 core" not in text  # stack 檔的註解不複製


def test_codeowners_without_stack_file(fake_templates, tmp_path):
    write(fake_templates / "core" / ".github" / "CODEOWNERS", "/.claude/ @<owner>\n")
    target = tmp_path / "proj"
    assert cli.main(["--target", str(target)]) == 0
    assert (target / ".github" / "CODEOWNERS").read_text(encoding="utf-8") == "/.claude/ @<owner>\n"


def test_stack_docs_do_not_overwrite_core_docs(fake_templates, tmp_path):
    write(fake_templates / "stacks" / "demo" / "docs" / "guides" / "extra.md", "stack\n")
    write(fake_templates / "stacks" / "demo" / "docs" / "README.md", "stack readme\n")
    target = tmp_path / "proj"
    assert cli.main(["--target", str(target)]) == 0
    assert (target / "docs" / "guides" / "extra.md").read_text(encoding="utf-8") == "stack\n"
    assert (target / "docs" / "README.md").read_text(encoding="utf-8") == "docs\n"


def test_launcher_files_copied(real_target):
    hooks = real_target / ".claude" / "hooks"
    assert (hooks / "run_hook.sh").read_bytes().count(b"\r") == 0
    assert "*.sh text eol=lf" in (hooks / ".gitattributes").read_text(encoding="utf-8")


# ---- 錯誤輸入 ----


def test_invalid_stack(tmp_path, capsys):
    target = tmp_path / "proj"
    assert cli.main(["--stack", "nope", "--target", str(target)]) == 1
    out = capsys.readouterr().out
    assert "找不到技術棧：nope" in out
    assert "python-fastapi" in out
    assert not target.exists()


def test_underscore_stack_rejected(tmp_path):
    assert cli.main(["--stack", "_template", "--target", str(tmp_path / "p")]) == 1


def test_target_is_file(tmp_path, capsys):
    target = write(tmp_path / "file.txt", "x")
    assert cli.main(["--target", str(target)]) == 1
    captured = capsys.readouterr()
    assert "不是資料夾" in captured.out + captured.err
    assert target.read_text(encoding="utf-8") == "x"


# ---- fixture 模板 ----


def test_apply_custom_stack(fake_templates, tmp_path):
    target = tmp_path / "proj"
    assert cli.main(["--stack", "demo", "--target", str(target)]) == 0
    assert (target / ".claude" / "hooks" / "demo_hook.py").is_file()
    assert (target / ".claude" / "hooks" / "core_hook.py").is_file()
    assert (target / ".claude" / "skills" / "demo-skill" / "SKILL.md").is_file()
    assert (target / ".claude" / "agents" / "demo-agent.md").is_file()
    settings = json.loads((target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert settings["permissions"]["allow"] == ["Bash(ls:*)", "Bash(demo:*)"]
    assert "_comment" not in settings
    claude_md = (target / "CLAUDE.md").read_text(encoding="utf-8")
    assert "- demo 指令" in claude_md and "## Demo 規則" in claude_md
    assert "app/**" in (target / "REVIEW.md").read_text(encoding="utf-8")
    assert ".demo-cache/" in (target / ".gitignore").read_text(encoding="utf-8")
    # 特殊處理的檔案不會被原樣複製
    assert not (target / "CLAUDE.base.md").exists()


def test_target_created(fake_templates, tmp_path):
    target = tmp_path / "a" / "b" / "c"
    assert cli.main(["--target", str(target)]) == 0
    assert (target / "CLAUDE.md").is_file()


def test_no_overwrite_by_default(fake_templates, tmp_path, capsys):
    target = tmp_path / "proj"
    write(target / "CLAUDE.md", "custom md")
    write(target / ".claude" / "settings.json", "{}")
    assert cli.main(["--target", str(target)]) == 0
    assert (target / "CLAUDE.md").read_text(encoding="utf-8") == "custom md"
    settings = json.loads((target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert "permissions" in settings and "hooks" in settings
    out = capsys.readouterr().out
    assert "略過（已存在）：CLAUDE.md" in out
    assert "既有 CLAUDE.md 未修改" in out
    assert "合併：.claude/settings.json" in out


def test_force_overwrites(fake_templates, tmp_path):
    target = tmp_path / "proj"
    write(target / "CLAUDE.md", "custom md")
    write(target / ".claude" / "settings.json", "{}")
    write(target / ".claude" / "hooks" / "core_hook.py", "custom")
    assert cli.main(["--target", str(target), "--force"]) == 0
    assert "## Demo 規則" in (target / "CLAUDE.md").read_text(encoding="utf-8")
    assert "permissions" in json.loads(
        (target / ".claude" / "settings.json").read_text(encoding="utf-8")
    )
    assert (target / ".claude" / "hooks" / "core_hook.py").read_text(
        encoding="utf-8"
    ) == "print('core')\n"


def test_force_keeps_custom_gitignore(fake_templates, tmp_path):
    target = tmp_path / "proj"
    write(target / ".gitignore", "my-rule/\n")
    assert cli.main(["--target", str(target), "--force"]) == 0
    text = (target / ".gitignore").read_text(encoding="utf-8")
    assert "my-rule/" in text and ".env" in text


# ---- 選用 hooks（D1、D2）與 stack rules / agents（F2）----


OPTIONAL = (".claude/hooks/notify.py", ".claude/hooks/session_start.py")


def test_optional_hooks_not_copied_by_default(real_target):
    for rel in OPTIONAL:
        assert not (real_target / rel).exists(), rel
    assert not (real_target / ".claude" / "settings.local.json").exists()


@pytest.mark.parametrize(
    "flags,scripts,events",
    [
        (["--with-notify"], ["notify.py"], {"Notification"}),
        (["--with-session-start"], ["session_start.py"], {"SessionStart"}),
        (
            ["--with-notify", "--with-session-start"],
            ["notify.py", "session_start.py"],
            {"Notification", "SessionStart"},
        ),
    ],
)
def test_optional_hooks_registered(tmp_path, flags, scripts, events):
    target = tmp_path / "proj"
    assert cli.main(["--target", str(target), *flags]) == 0
    hooks = target / ".claude" / "hooks"
    present = {p.name for p in hooks.glob("*.py")}
    for script in ("notify.py", "session_start.py"):
        assert (script in present) == (script in scripts), script
    local = json.loads((target / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
    assert set(local["hooks"]) == events
    registered = {hook_script(h) for _, h in hook_commands(local)}
    assert registered == set(scripts)
    assert ".claude/settings.local.json" in (target / ".gitignore").read_text(encoding="utf-8")
    shared = json.loads((target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert not events & set(shared["hooks"])


def test_optional_hooks_merge_existing_local(tmp_path):
    target = tmp_path / "proj"
    write(
        target / ".claude" / "settings.local.json",
        json.dumps({"permissions": {"allow": ["Bash(make:*)"]}}),
    )
    assert cli.main(["--target", str(target), "--with-session-start"]) == 0
    local = json.loads((target / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
    assert local["permissions"]["allow"] == ["Bash(make:*)"]
    assert "SessionStart" in local["hooks"]
    assert cli.main(["--target", str(target), "--with-session-start"]) == 0
    again = json.loads((target / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
    assert again == local


def test_stack_rules_and_agents_copied(fake_templates, tmp_path):
    write(
        fake_templates / "stacks" / "demo" / "rules" / "db.md",
        "---\npaths:\n  - db/**\n---\n- rule\n",
    )
    target = tmp_path / "proj"
    assert cli.main(["--target", str(target)]) == 0
    assert (target / ".claude" / "rules" / "db.md").is_file()
    assert (target / ".claude" / "agents" / "demo-agent.md").is_file()


# ---- 既有專案：settings.json 合併、雜物、--stack 驗證 ----


def test_existing_settings_registers_hooks(tmp_path):
    target = tmp_path / "proj"
    write(
        target / ".claude" / "settings.json",
        json.dumps({"permissions": {"allow": ["Bash(make:*)"]}}),
    )
    assert cli.main(["--target", str(target)]) == 0
    settings = json.loads((target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert settings["permissions"]["allow"][0] == "Bash(make:*)"
    scripts = [hook_script(h) for _, h in hook_commands(settings)]
    for script in ("block_dangerous_bash.py", "protect_files.py", "ruff_format.py"):
        assert scripts.count(script) == 1, script
    assert "Bash(git add .)" in settings["permissions"]["deny"]


def test_existing_old_format_hooks_replaced(tmp_path):
    target = tmp_path / "proj"
    old = 'python3 -X utf8 "$CLAUDE_PROJECT_DIR"/.claude/hooks/block_dangerous_bash.py'
    write(
        target / ".claude" / "settings.json",
        json.dumps(
            {
                "hooks": {
                    "PreToolUse": [
                        {"matcher": "Bash", "hooks": [{"type": "command", "command": old}]}
                    ]
                }
            }
        ),
    )
    assert cli.main(["--target", str(target)]) == 0
    settings = json.loads((target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    commands = [h["command"] for _, h in hook_commands(settings)]
    assert old not in commands
    assert [hook_script({"command": c}) for c in commands].count("block_dangerous_bash.py") == 1


@pytest.mark.parametrize("content", ["{not json", "[]", '{"hooks": []}'])
def test_invalid_existing_settings_aborts(tmp_path, capsys, content):
    target = tmp_path / "proj"
    write(target / ".claude" / "settings.json", content)
    before = tree(target)
    assert cli.main(["--target", str(target)]) == 1
    assert tree(target) == before
    assert "無法解析" in capsys.readouterr().err


def test_force_keeps_existing_permissions(tmp_path):
    target = tmp_path / "proj"
    write(
        target / ".claude" / "settings.json",
        json.dumps({"permissions": {"allow": ["Bash(make:*)"]}, "model": "x"}),
    )
    assert cli.main(["--target", str(target), "--force"]) == 0
    settings = json.loads((target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert "Bash(make:*)" in settings["permissions"]["allow"]
    assert settings["model"] == "x"
    assert "protect_files.py" in {hook_script(h) for _, h in hook_commands(settings)}


def test_existing_settings_reapply_idempotent(tmp_path, capsys):
    target = tmp_path / "proj"
    write(
        target / ".claude" / "settings.json",
        json.dumps({"permissions": {"allow": ["Bash(make:*)"]}}),
    )
    assert cli.main(["--target", str(target)]) == 0
    before = tree(target)
    capsys.readouterr()
    assert cli.main(["--target", str(target)]) == 0
    assert tree(target) == before
    assert "已是最新：.claude/settings.json" in capsys.readouterr().out


def test_unregistered_hook_fails(tmp_path, monkeypatch, capsys):
    target = tmp_path / "proj"
    write(target / ".claude" / "settings.json", "{}")
    monkeypatch.setattr(cli, "merge_into_existing", lambda existing, template, managed: existing)
    assert cli.main(["--target", str(target)]) == 1
    err = capsys.readouterr().err
    assert "已複製但未註冊" in err
    assert "block_dangerous_bash.py" in err and "protect_files.py" in err


def test_junk_files_not_copied(fake_templates, tmp_path):
    for name in cli.JUNK_NAMES:
        write(fake_templates / "core" / name, "junk")
        write(fake_templates / "core" / "docs" / name, "junk")
        write(fake_templates / "stacks" / "demo" / "hooks" / name, "junk")
    target = tmp_path / "proj"
    assert cli.main(["--target", str(target)]) == 0
    assert not [p for p in target.rglob("*") if p.name in cli.JUNK_NAMES]


@pytest.mark.parametrize("stack", ["../core", "../stacks/python-fastapi", "python-fastapi/"])
def test_stack_path_traversal_rejected(tmp_path, stack):
    target = tmp_path / "proj"
    assert cli.main(["--stack", stack, "--target", str(target)]) == 1
    assert not target.exists()
