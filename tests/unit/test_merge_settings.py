import copy
import json

from conftest import cli

HOOK_A = {"matcher": "Bash", "hooks": [{"type": "command", "command": "a"}]}
HOOK_B = {"matcher": "Read", "hooks": [{"type": "command", "command": "b"}]}
HOOK_C = {"matcher": "Edit", "hooks": [{"type": "command", "command": "c"}]}


def test_permission_lists_dedup():
    result = cli.merge_settings(
        {"permissions": {"allow": ["A", "B"]}}, {"permissions": {"allow": ["B", "C"]}}
    )
    assert result["permissions"]["allow"] == ["A", "B", "C"]


def test_permission_scalar_overrides():
    result = cli.merge_settings(
        {"permissions": {"defaultMode": "default"}}, {"permissions": {"defaultMode": "plan"}}
    )
    assert result["permissions"]["defaultMode"] == "plan"


def test_hooks_events_merged():
    base = {"hooks": {"PreToolUse": [HOOK_A, HOOK_B]}}
    extra = {"hooks": {"PostToolUse": [HOOK_C]}}
    result = cli.merge_settings(base, extra)
    assert result["hooks"]["PreToolUse"] == [HOOK_A, HOOK_B]
    assert result["hooks"]["PostToolUse"] == [HOOK_C]


def test_identical_hook_entry_not_duplicated():
    base = {"hooks": {"PreToolUse": [HOOK_A]}}
    extra = {"hooks": {"PreToolUse": [copy.deepcopy(HOOK_A), HOOK_B]}}
    result = cli.merge_settings(base, extra)
    assert result["hooks"]["PreToolUse"] == [HOOK_A, HOOK_B]


def test_underscore_keys_dropped():
    result = cli.merge_settings({}, {"_comment": "x", "model": "m"})
    assert "_comment" not in result
    assert result["model"] == "m"


def test_other_keys_overridden():
    assert cli.merge_settings({"model": "a"}, {"model": "b"})["model"] == "b"


def test_inputs_not_mutated():
    base = {"permissions": {"allow": ["A"]}, "hooks": {"PreToolUse": [HOOK_A]}}
    extra = {"permissions": {"allow": ["B"]}, "hooks": {"PreToolUse": [HOOK_B]}}
    base_copy, extra_copy = copy.deepcopy(base), copy.deepcopy(extra)
    cli.merge_settings(base, extra)
    assert base == base_copy
    assert extra == extra_copy


# ---- 合併進既有設定（merge_into_existing、hook_scripts）----

NEW_BASH = 'sh "$CLAUDE_PROJECT_DIR"/.claude/hooks/run_hook.sh guard block_dangerous_bash.py'
OLD_BASH = 'python3 -X utf8 "$CLAUDE_PROJECT_DIR"/.claude/hooks/block_dangerous_bash.py'
MY_HOOK = 'python3 "$CLAUDE_PROJECT_DIR"/.claude/hooks/my_hook.py'
TEMPLATE = {
    "_comment": "x",
    "permissions": {"allow": ["Bash(git status)"], "deny": ["Bash(git add .)"]},
    "hooks": {
        "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": NEW_BASH}]}]
    },
}
MANAGED = {"block_dangerous_bash.py"}


def commands(settings):
    return [
        h["command"] for entries in settings["hooks"].values() for e in entries for h in e["hooks"]
    ]


def test_existing_allow_kept_first():
    result = cli.merge_into_existing(
        {"permissions": {"allow": ["Bash(make:*)", "Bash(git status)"]}}, TEMPLATE, MANAGED
    )
    assert result["permissions"]["allow"] == ["Bash(make:*)", "Bash(git status)"]
    assert result["permissions"]["deny"] == ["Bash(git add .)"]


def test_existing_scalar_keys_kept():
    template = {**TEMPLATE, "model": "y", "env": {"A": "1"}}
    result = cli.merge_into_existing({"model": "x"}, template, MANAGED)
    assert result["model"] == "x"
    assert result["env"] == {"A": "1"}
    assert "_comment" not in result


def test_existing_permission_scalar_kept():
    template = {"permissions": {"defaultMode": "plan"}}
    result = cli.merge_into_existing({"permissions": {"defaultMode": "default"}}, template, set())
    assert result["permissions"]["defaultMode"] == "default"


def test_old_hook_format_replaced():
    existing = {
        "hooks": {
            "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": OLD_BASH}]}]
        }
    }
    result = cli.merge_into_existing(existing, TEMPLATE, MANAGED)
    assert commands(result) == [NEW_BASH]


def test_user_hook_in_same_entry_kept():
    existing = {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Bash",
                    "hooks": [
                        {"type": "command", "command": OLD_BASH},
                        {"type": "command", "command": MY_HOOK},
                    ],
                }
            ]
        }
    }
    result = cli.merge_into_existing(existing, TEMPLATE, MANAGED)
    assert commands(result) == [MY_HOOK, NEW_BASH]


def test_template_hook_already_in_mixed_entry_not_duplicated():
    existing = {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Bash",
                    "hooks": [
                        {"type": "command", "command": MY_HOOK},
                        {"type": "command", "command": NEW_BASH},
                    ],
                }
            ]
        }
    }
    assert cli.merge_into_existing(existing, TEMPLATE, MANAGED)["hooks"] == existing["hooks"]


def test_other_events_untouched():
    existing = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo done"}]}]}}
    result = cli.merge_into_existing(existing, TEMPLATE, MANAGED)
    assert result["hooks"]["Stop"] == existing["hooks"]["Stop"]
    assert commands(result) == ["echo done", NEW_BASH]


def test_merge_into_existing_idempotent():
    existing = {
        "model": "x",
        "permissions": {"allow": ["Bash(make:*)"]},
        "hooks": {
            "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": OLD_BASH}]}]
        },
    }
    once = cli.merge_into_existing(existing, TEMPLATE, MANAGED)
    assert cli.merge_into_existing(once, TEMPLATE, MANAGED) == once


def test_merge_into_existing_inputs_not_mutated():
    existing = {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"command": OLD_BASH}]}]}}
    existing_copy, template_copy = copy.deepcopy(existing), copy.deepcopy(TEMPLATE)
    cli.merge_into_existing(existing, TEMPLATE, MANAGED)
    assert existing == existing_copy
    assert TEMPLATE == template_copy


def test_hook_scripts_both_formats():
    settings = {
        "hooks": {
            "PreToolUse": [
                {"matcher": "Bash", "hooks": [{"command": NEW_BASH}, {"command": OLD_BASH}]},
                {
                    "matcher": "Read",
                    "hooks": [
                        {"command": "sh .claude/hooks/run_hook.sh soft ruff_format.py"},
                        {"command": "echo no-script"},
                    ],
                },
            ]
        }
    }
    assert cli.hook_scripts(settings) == {"block_dangerous_bash.py", "ruff_format.py"}


def test_hook_scripts_real_template():
    settings = cli.merge_settings(
        json.loads((cli.CORE / ".claude" / "settings.json").read_text("utf-8")),
        json.loads((cli.STACKS / "python-fastapi" / "settings.stack.json").read_text("utf-8")),
    )
    assert cli.hook_scripts(settings) == {
        "block_dangerous_bash.py",
        "protect_files.py",
        "ruff_format.py",
        "stop_check.py",
    }


PROTECT = 'sh "$CLAUDE_PROJECT_DIR"/.claude/hooks/run_hook.sh guard protect_files.py'
NEW_MATCHER = "Read|Edit|MultiEdit|Write|Grep"
PROTECT_TEMPLATE = {
    "hooks": {
        "PreToolUse": [{"matcher": NEW_MATCHER, "hooks": [{"type": "command", "command": PROTECT}]}]
    }
}


def test_same_hook_new_matcher_moved():
    """同一個 hook 項目、matcher 不同（例如模板擴大範圍）→ 移到模板的 matcher，只註冊一次。"""
    existing = {
        "hooks": {
            "PreToolUse": [
                {"matcher": "Read|Edit|Write", "hooks": [{"type": "command", "command": PROTECT}]}
            ]
        }
    }
    result = cli.merge_into_existing(existing, PROTECT_TEMPLATE, {"protect_files.py"})
    assert result["hooks"]["PreToolUse"] == PROTECT_TEMPLATE["hooks"]["PreToolUse"]
    assert cli.merge_into_existing(result, PROTECT_TEMPLATE, {"protect_files.py"}) == result


def test_new_matcher_user_hook_in_old_entry_kept():
    existing = {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Read|Edit|Write",
                    "hooks": [
                        {"type": "command", "command": MY_HOOK},
                        {"type": "command", "command": PROTECT},
                    ],
                }
            ]
        }
    }
    result = cli.merge_into_existing(existing, PROTECT_TEMPLATE, {"protect_files.py"})
    assert result["hooks"]["PreToolUse"] == [
        {"matcher": "Read|Edit|Write", "hooks": [{"type": "command", "command": MY_HOOK}]},
        PROTECT_TEMPLATE["hooks"]["PreToolUse"][0],
    ]


def test_mixed_entry_idempotent():
    existing = {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Bash",
                    "hooks": [
                        {"type": "command", "command": MY_HOOK},
                        {"type": "command", "command": OLD_BASH},
                    ],
                }
            ]
        }
    }
    once = cli.merge_into_existing(existing, TEMPLATE, MANAGED)
    twice = cli.merge_into_existing(once, TEMPLATE, MANAGED)
    assert twice == once
    assert commands(twice) == [MY_HOOK, NEW_BASH]
