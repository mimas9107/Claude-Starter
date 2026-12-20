"""root CI 設定的字串檢查（不引入 YAML 依賴）。"""

import re

import pytest
from conftest import REPO

CI = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")


def test_triggers():
    on = CI.split("\non:\n", 1)[1].split("\n\n", 1)[0]
    assert "  pull_request:" in on
    assert "  push:\n    branches: [main]" in on


def test_runs_verify():
    assert "run: uv sync --group dev" in CI
    assert "run: uv run python scripts/verify.py verify" in CI
    assert "pytest" not in CI


def test_matrix():
    assert "os: [ubuntu-latest, windows-latest]" in CI
    assert 'python: ["3.9", "3.13"]' in CI
    assert "fail-fast: false" in CI


def test_least_privilege():
    assert "permissions:\n  contents: read" in CI


# ---- 產生到使用者專案的 CI（由 stack 提供） ----

STACK_CI = sorted((REPO / "stacks").glob("*/github/workflows/ci.yml"))
PINNED = re.compile(r"uses: [\w.-]+/[\w.-]+@[0-9a-f]{40} # v\d")


def test_every_stack_has_ci():
    stacks = sorted(p.name for p in (REPO / "stacks").iterdir() if p.is_dir())
    assert [p.parents[2].name for p in STACK_CI] == stacks


@pytest.mark.parametrize("path", STACK_CI, ids=lambda p: p.parents[2].name)
def test_stack_ci(path):
    text = path.read_text(encoding="utf-8")
    on = text.split("\non:\n", 1)[1].split("\n\n", 1)[0]
    assert "  pull_request:\n" in on
    assert "  push:\n    branches: [main]" in on
    assert "paths" not in on
    assert not re.search(r"^\s+if:", text, re.MULTILINE)  # 被略過的 job 會算成通過
    assert "secrets." not in text
    assert "permissions:\n  contents: read" in text
    assert "\n  check:\n" in text  # 分支規則依 job 名稱要求
    steps = re.findall(r"^      - (?:run|uses): .*$", text, re.MULTILINE)
    assert steps[-1] == "      - run: sh scripts/check.sh"
    uses = [s for s in steps if "uses:" in s]
    assert uses and all(PINNED.search(s) for s in uses), uses
