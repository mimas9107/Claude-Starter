import os

import pytest
from conftest import REPO, run_hook

HOOK = REPO / "core" / ".claude" / "hooks" / "protect_files.py"


def call(tool, path, key="file_path"):
    return run_hook(HOOK, {"tool_name": tool, "tool_input": {key: path}})


@pytest.mark.parametrize(
    "path",
    [
        ".env",
        "./config/.env.local",
        "/home/u/.ssh/id_rsa",
        "certs/a.pem",
        "secrets/x.txt",
        "src/../.env",
        "deploy/prod.key",
        "C:\\proj\\.env",
        "C:\\proj\\secrets\\db.txt",
    ],
)
def test_blocks_secrets(path):
    r = call("Read", path)
    assert r.returncode == 2
    assert "機密檔案" in r.stderr


@pytest.mark.parametrize(
    "path", [".ENV", "Secrets/x", "A.PEM", ".Env.Production", "config/secrets"]
)
def test_case_insensitive(path):
    assert call("Read", path).returncode == 2


@pytest.mark.parametrize("tool", ["Read", "Edit", "Write"])
def test_env_example_allowed(tool):
    assert call(tool, "app/.env.example").returncode == 0


@pytest.mark.parametrize("tool", ["Edit", "Write", "MultiEdit"])
def test_lockfile_write_blocked(tool):
    r = call(tool, "uv.lock")
    assert r.returncode == 2
    assert "lockfile" in r.stderr or "uv.lock" in r.stderr


def test_lockfile_read_allowed():
    assert call("Read", "uv.lock").returncode == 0


@pytest.mark.parametrize(
    "path",
    [
        "app/main.py",
        "docs/secrets-handling.md",
        "environment.py",
        "key_utils.py",
        "src/env/settings.py",
    ],
)
def test_no_false_positive(path):
    r = call("Edit", path)
    assert r.returncode == 0, r.stderr


def test_grep_path():
    assert call("Grep", ".env", key="path").returncode == 2
    assert call("Grep", "src", key="path").returncode == 0


@pytest.mark.parametrize("payload", ["not json", "[]", '{"tool_input": "x"}'])
def test_malformed_fails_closed(payload):
    r = run_hook(HOOK, payload)
    assert r.returncode == 2
    assert "無法解析 hook 輸入" in r.stderr


def test_missing_path_allowed():
    assert run_hook(HOOK, {"tool_name": "Read", "tool_input": {}}).returncode == 0


def test_blocks_even_with_non_utf8_stdio():
    import os

    env = dict(os.environ, PYTHONIOENCODING="cp1252")
    r = run_hook(HOOK, {"tool_name": "Read", "tool_input": {"file_path": ".env"}}, env=env)
    assert r.returncode == 2, r.stderr
    assert "已阻擋" in r.stderr  # 訊息保持可讀


# ---- 強制層檔案：只擋寫入 ----

ENFORCEMENT = [
    ".claude/settings.json",
    ".claude/settings.local.json",
    ".claude/hooks/run_hook.sh",
    ".claude/hooks/stop_check.py",
    "scripts/check.sh",
    ".github/workflows/ci.yml",
    ".github/CODEOWNERS",
]


def call_in(tool, path, root, cwd=None):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=root)
    payload = {"tool_name": tool, "tool_input": {"file_path": path}}
    if cwd is not None:
        payload["cwd"] = cwd
    return run_hook(HOOK, payload, env=env)


@pytest.mark.parametrize("rel", ENFORCEMENT)
@pytest.mark.parametrize("tool", ["Edit", "MultiEdit", "Write"])
def test_enforcement_write_blocked(tool, rel):
    r = call_in(tool, f"/work/proj/{rel}", "/work/proj")
    assert r.returncode == 2
    assert "強制層檔案" in r.stderr


@pytest.mark.parametrize("rel", ENFORCEMENT)
def test_enforcement_read_allowed(rel):
    assert call_in("Read", f"/work/proj/{rel}", "/work/proj").returncode == 0


@pytest.mark.parametrize(
    "path,cwd",
    [
        (".claude/settings.json", "/work/proj"),
        ("SCRIPTS/Check.sh", "/work/proj"),
        ("/work/proj/app/../.claude/hooks/x.py", None),
        ("C:\\work\\proj\\.github\\workflows\\ci.yml", None),
        ("../.claude/settings.json", "/work/proj/app"),
    ],
)
def test_enforcement_path_forms(path, cwd):
    root = "C:\\work\\proj" if path.startswith("C:") else "/work/proj"
    assert call_in("Write", path, root, cwd).returncode == 2


@pytest.mark.parametrize(
    "rel",
    [
        "core/.claude/settings.json",
        "core/.claude/hooks/protect_files.py",
        "stacks/python-fastapi/scripts/check.sh",
        "app/scripts_check.sh",
        ".claude/agents/x.md",
        ".github/scripts/review_plan.py",
    ],
)
def test_enforcement_template_paths_inside_project_allowed(rel):
    """模板與非強制層路徑：在專案根目錄內只以相對路徑比對，不誤擋。"""
    assert call_in("Edit", f"/work/proj/{rel}", "/work/proj").returncode == 0


@pytest.mark.parametrize(
    "path", ["/home/u/.claude/settings.json", "/other/repo/.github/workflows/x.yml"]
)
def test_enforcement_outside_project_blocked(path):
    """專案根目錄外無法判斷是否為模板，往多擋的方向處理。"""
    assert call_in("Write", path, "/work/proj").returncode == 2


def test_enforcement_tilde_path_blocked(tmp_path):
    """~ 開頭的路徑先展開；不能被接在 cwd 後面變成根目錄內的「非強制層」路徑。"""
    home = tmp_path / "home"
    project = home / "proj"
    project.mkdir(parents=True)
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(project), HOME=str(home), USERPROFILE=str(home))
    for path in ("~/proj/.claude/settings.json", "~nobody-xyz/proj/.claude/settings.json"):
        payload = {"tool_name": "Write", "tool_input": {"file_path": path}, "cwd": str(project)}
        r = run_hook(HOOK, payload, env=env)
        assert r.returncode == 2, path
