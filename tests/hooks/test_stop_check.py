"""stop_check.py：scripts/check.sh 通過才讓 Claude 停下；以 tmp 專案與假的 check.sh 測試。"""

import json
import os
import shutil
import subprocess

import pytest
from conftest import REPO, run_hook, write

HOOK = REPO / "core" / ".claude" / "hooks" / "stop_check.py"

pytestmark = pytest.mark.skipif(shutil.which("sh") is None, reason="需要 sh")


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    return root


def env_for(tmp_path, project, **extra):
    env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE_")}
    temp = tmp_path / "temp"
    temp.mkdir(exist_ok=True)
    env.update({"TMPDIR": str(temp), "TEMP": str(temp), "TMP": str(temp)})
    env["CLAUDE_PROJECT_DIR"] = str(project)
    env.update(extra)
    return env


def check_script(project, body):
    write(project / "scripts" / "check.sh", "#!/bin/sh\n" + body + "\n")


PAYLOAD = {"hook_event_name": "Stop", "session_id": "abc-123", "stop_hook_active": False}


def test_disabled_outside_cloud(tmp_path, project):
    check_script(project, "exit 1")
    r = run_hook(HOOK, PAYLOAD, env=env_for(tmp_path, project))
    assert r.returncode == 0, r.stderr
    assert r.stderr == ""


@pytest.mark.parametrize(
    "flag", [{"CLAUDE_CODE_REMOTE": "true"}, {"CLAUDE_STARTER_STOP_CHECK": "1"}]
)
def test_passing_check_allows_stop(tmp_path, project, flag):
    check_script(project, "echo all good")
    r = run_hook(HOOK, PAYLOAD, env=env_for(tmp_path, project, **flag))
    assert r.returncode == 0, r.stderr


def test_failing_check_blocks_with_output(tmp_path, project):
    check_script(project, "echo 'FAILED tests/test_x.py::test_y'; exit 1")
    r = run_hook(HOOK, PAYLOAD, env=env_for(tmp_path, project, CLAUDE_CODE_REMOTE="true"))
    assert r.returncode == 2
    assert "FAILED tests/test_x.py::test_y" in r.stderr
    assert "BLOCKED" in r.stderr


def test_gives_up_after_max_tries(tmp_path, project):
    check_script(project, "exit 1")
    env = env_for(tmp_path, project, CLAUDE_STARTER_STOP_CHECK="1")
    codes = [run_hook(HOOK, PAYLOAD, env=env).returncode for _ in range(3)]
    assert codes == [2, 2, 2]
    r = run_hook(HOOK, PAYLOAD, env=env)
    assert r.returncode == 0
    assert "systemMessage" in json.loads(r.stdout)
    # 放行後計數重設：下一次失敗又會擋
    assert run_hook(HOOK, PAYLOAD, env=env).returncode == 2


def test_pass_resets_counter(tmp_path, project):
    env = env_for(tmp_path, project, CLAUDE_STARTER_STOP_CHECK="1")
    check_script(project, "exit 1")
    assert run_hook(HOOK, PAYLOAD, env=env).returncode == 2
    check_script(project, "exit 0")
    assert run_hook(HOOK, PAYLOAD, env=env).returncode == 0
    check_script(project, "exit 1")
    for _ in range(3):
        assert run_hook(HOOK, PAYLOAD, env=env).returncode == 2


def test_sessions_counted_separately(tmp_path, project):
    check_script(project, "exit 1")
    env = env_for(tmp_path, project, CLAUDE_STARTER_STOP_CHECK="1")
    for _ in range(3):
        run_hook(HOOK, PAYLOAD, env=env)
    other = dict(PAYLOAD, session_id="other")
    assert run_hook(HOOK, other, env=env).returncode == 2


def test_missing_check_script_blocks(tmp_path, project):
    r = run_hook(HOOK, PAYLOAD, env=env_for(tmp_path, project, CLAUDE_CODE_REMOTE="true"))
    assert r.returncode == 2
    assert "BLOCKED" in r.stderr


def test_unsafe_session_id_stays_in_temp(tmp_path, project):
    check_script(project, "exit 1")
    env = env_for(tmp_path, project, CLAUDE_STARTER_STOP_CHECK="1")
    payload = dict(PAYLOAD, session_id="../../escape")
    assert run_hook(HOOK, payload, env=env).returncode == 2
    files = [p.name for p in (tmp_path / "temp").iterdir()]
    assert len(files) == 1 and "/" not in files[0] and ".." not in files[0]


def test_malformed_input_uses_project_dir(tmp_path, project):
    check_script(project, "exit 0")
    r = run_hook(HOOK, "not json", env=env_for(tmp_path, project, CLAUDE_CODE_REMOTE="true"))
    assert r.returncode == 0, r.stderr


def test_cwd_fallback(tmp_path, project):
    check_script(project, "exit 1")
    env = env_for(tmp_path, project, CLAUDE_CODE_REMOTE="true")
    del env["CLAUDE_PROJECT_DIR"]
    r = run_hook(HOOK, dict(PAYLOAD, cwd=str(project)), env=env)
    assert r.returncode == 2


def test_missing_check_script_gives_up_after_max_tries(tmp_path, project):
    """缺少 check.sh 也計入次數，否則 Claude 永遠停不下來。"""
    env = env_for(tmp_path, project, CLAUDE_CODE_REMOTE="true")
    codes = [run_hook(HOOK, PAYLOAD, env=env).returncode for _ in range(3)]
    assert codes == [2, 2, 2]
    r = run_hook(HOOK, PAYLOAD, env=env)
    assert r.returncode == 0
    assert "systemMessage" in json.loads(r.stdout)


def test_unwritable_counter_allows_stop(tmp_path, project):
    """計數檔寫不進去就無法保證會停，直接放行並提醒。"""
    check_script(project, "exit 1")
    env = env_for(tmp_path, project, CLAUDE_STARTER_STOP_CHECK="1")
    blocker = tmp_path / "temp" / "claude-starter-stop-abc-123.tries"
    blocker.mkdir()  # 同名資料夾：read 回 0、write 失敗
    r = run_hook(HOOK, PAYLOAD, env=env)
    assert r.returncode == 0
    assert "systemMessage" in json.loads(r.stdout)


needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="需要 git")

ECHO_FLAG = 'echo "skip=${CLAUDE_STARTER_SKIP_ACCEPTANCE:-0}"; exit 1'


def git(project, *args):
    subprocess.run(["git", *args], cwd=project, check=True, capture_output=True)


@needs_git
def test_pending_acceptance_tests_are_skipped(tmp_path, project):
    """tests/acceptance/ 未 commit（等待審閱）時，要求 check.sh 排除驗收測試。"""
    git(project, "init", "-q")
    check_script(project, ECHO_FLAG)
    write(project / "tests" / "acceptance" / "orders" / "test_orders.py", "def test_x(): pass\n")
    r = run_hook(HOOK, PAYLOAD, env=env_for(tmp_path, project, CLAUDE_CODE_REMOTE="true"))
    assert "skip=1" in r.stderr


@needs_git
def test_committed_acceptance_tests_run(tmp_path, project):
    git(project, "init", "-q")
    check_script(project, ECHO_FLAG)
    write(project / "tests" / "acceptance" / "orders" / "test_orders.py", "def test_x(): pass\n")
    git(project, "add", "--", "tests")
    git(project, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "x")
    r = run_hook(HOOK, PAYLOAD, env=env_for(tmp_path, project, CLAUDE_CODE_REMOTE="true"))
    assert "skip=0" in r.stderr
