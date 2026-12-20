"""agent 定義的靜態 contract 檢查。"""

import re

from conftest import REPO

AGENTS = REPO / "core" / ".claude" / "agents"
WRITE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


def frontmatter(text):
    body = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL).group(1)
    return dict(line.split(":", 1) for line in body.splitlines() if ":" in line)


def tools_of(name):
    fields = frontmatter((AGENTS / f"{name}.md").read_text(encoding="utf-8"))
    return {t.strip() for t in fields["tools"].split(",")}


VERIFIER = (
    (AGENTS / "verifier.md").read_text(encoding="utf-8")
    if (AGENTS / "verifier.md").exists()
    else ""
)


def test_verifier_read_only_tools():
    fields = frontmatter(VERIFIER)
    assert fields["name"].strip() == "verifier"
    assert not tools_of("verifier") & WRITE_TOOLS


def test_verifier_output_contract():
    for heading in (
        "## Verification Summary",
        "## Commands Executed",
        "## Acceptance Criteria",
        "## Failures",
        "## Not Verified",
        "## Risks",
    ):
        assert heading in VERIFIER, heading


def test_verifier_status_rules():
    assert "Status: PASS / FAIL / BLOCKED / NOT RUN" in VERIFIER
    assert "沒有 exit code 0 的執行證據不可標 PASS" in VERIFIER


def test_verifier_restrictions():
    for rule in ("不可修改任何檔案", "不可執行「Lint 自動修正」", "不可執行外部寫入操作"):
        assert rule in VERIFIER, rule


def test_verifier_uses_quality_gate():
    assert "Quality Gate" in VERIFIER


def test_read_only_agents_have_no_write_tools():
    for name in ("code-reviewer", "researcher", "verifier"):
        assert not tools_of(name) & WRITE_TOOLS, name


def test_workflow_uses_verifier():
    review = (REPO / "core" / ".claude" / "skills" / "review-changes" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    base = (REPO / "core" / "CLAUDE.base.md").read_text(encoding="utf-8")
    assert "**verifier**" in review
    assert "Status 非 PASS 時，審查結果不可標為「通過」" in review
    assert "交給 verifier subagent 執行 Quality Gate" in base


def load(name):
    path = AGENTS / f"{name}.md"
    return path.read_text(encoding="utf-8") if path.exists() else ""


def test_all_agents_frontmatter():
    agents = sorted(AGENTS.glob("*.md"))
    assert len(agents) >= 5
    for path in agents:
        fields = frontmatter(path.read_text(encoding="utf-8"))
        assert fields.get("name", "").strip() == path.stem, path.name
        assert fields.get("description", "").strip(), path.name
        assert fields.get("tools", "").strip(), path.name


# ---- architect ----


def test_architect_tools():
    assert frontmatter(load("architect"))["name"].strip() == "architect"
    assert tools_of("architect") == {"Read", "Grep", "Glob"}


def test_architect_output_contract():
    text = load("architect")
    for heading in (
        "## Current Architecture",
        "## Proposed Options",
        "## Recommendation",
        "## Impact",
        "## ADR Needed",
        "## Open Questions",
    ):
        assert heading in text, heading


def test_architect_triggers():
    text = load("architect")
    for trigger in (
        "多個模組或多層",
        "DB schema / migration",
        "新增第三方服務或 SDK",
        "API contract 重大改動",
        "重構既有架構",
        "多種方案有顯著 trade-off",
    ):
        assert trigger in text, trigger


def test_architect_non_triggers():
    text = load("architect")
    for item in ("小型 bug", "typo", "單檔簡單修改"):
        assert item in text, item


def test_architect_evidence_rule():
    assert "每個關於現況的敘述都要附 `檔案:行號`" in load("architect")
    assert "查不到的寫進 Open Questions，不可假設" in load("architect")


def test_architect_restrictions():
    text = load("architect")
    assert "不可修改任何檔案" in text
    assert "推薦方案由主對話與使用者確認" in text


def test_architect_requires_alternatives():
    text = load("architect")
    assert "### Option A" in text and "### Option B" in text
    assert "只有一個可行方案時要說明理由" in text


def test_plan_feature_uses_architect_conditionally():
    text = (REPO / "core" / ".claude" / "skills" / "plan-feature" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    assert "符合 architect 觸發條件時交給 architect" in text
    assert "整合 architect 報告到規格的設計段" in text


# ---- security-reviewer ----


def test_security_reviewer_tools():
    assert frontmatter(load("security-reviewer"))["name"].strip() == "security-reviewer"
    assert not tools_of("security-reviewer") & WRITE_TOOLS


def test_security_reviewer_statuses():
    assert "Status: PASS / FINDINGS / BLOCKED / NOT APPLICABLE" in load("security-reviewer")


def test_security_finding_fields():
    text = load("security-reviewer")
    for field in (
        "ID",
        "Severity",
        "Category",
        "File/Line",
        "Evidence",
        "Impact",
        "Recommendation",
    ):
        assert f"- {field}:" in text, field


def test_security_severity_scale():
    assert "Critical / High / Medium / Low" in load("security-reviewer")


def test_security_no_speculation():
    assert "沒有證據的推測不可列為 finding，改列 Residual Risks" in load("security-reviewer")


def test_security_restrictions():
    text = load("security-reviewer")
    assert "不可修改任何檔案" in text
    assert "不可自行接受風險" in text


def test_security_triggers():
    text = load("security-reviewer")
    for trigger in (
        "Authentication / Authorization",
        "Session、Token、Credential",
        "User input / validation",
        "SQL、ORM query、file upload",
        "External API、webhook",
        "Secrets、環境變數",
        "Database migration / 資料刪除",
        "Permission、admin 功能",
        "Deployment、infrastructure",
        "reviewer 判定涉及安全風險",
    ):
        assert trigger in text, trigger


def test_security_scope_vs_code_reviewer():
    assert "只審安全類別，不重複回報一般正確性與風格問題" in load("security-reviewer")


def test_review_uses_security_reviewer_conditionally():
    text = (REPO / "core" / ".claude" / "skills" / "review-changes" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    assert "diff 符合 security-reviewer 觸發條件時另交給 security-reviewer" in text
    assert "重複項只保留一筆" in text


def test_third_party_source_delegated_to_researcher():
    base = (REPO / "core" / "CLAUDE.base.md").read_text(encoding="utf-8")
    assert "大範圍查第三方套件原始碼" in base
    assert "交給 researcher subagent，只回傳結論" in base
    assert "第三方套件原始碼" in frontmatter(load("researcher"))["description"]


def test_test_writer_leaves_acceptance_tests_alone():
    text = (AGENTS / "test-writer.md").read_text(encoding="utf-8")
    assert "不修改 `tests/acceptance/`" in text


def test_verifier_checks_acceptance_tests_unchanged():
    assert "test: add acceptance tests" in VERIFIER
    assert "git diff <該 commit> -- tests/acceptance/" in VERIFIER
    assert "驗收測試在審閱 commit 之後被修改" in VERIFIER
