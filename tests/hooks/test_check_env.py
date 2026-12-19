"""user/hooks/check_env.py：只在有問題時輸出警告，永遠 exit 0。"""

import json
import os
import shutil
import subprocess
import sys

import pytest
from conftest import REPO, run_hook, write

HOOK = REPO / "user" / "hooks" / "check_env.py"


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    return root


def env_for(tmp_path, project, sandbox):
    home = tmp_path / "claude-home"
    settings = {"sandbox": {"enabled": True}} if sandbox else {}
    write(home / "settings.json", json.dumps(settings))
    env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE_")}
    env.update({"CLAUDE_CONFIG_DIR": str(home), "CLAUDE_PROJECT_DIR": str(project)})
    return env


def add_remote(project, url):
    subprocess.run(["git", "init", "-q"], cwd=project, check=True)
    subprocess.run(["git", "remote", "add", "origin", url], cwd=project, check=True)


needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="需要 git")


def test_silent_without_sandbox(tmp_path, project):
    r = run_hook(HOOK, {"cwd": str(project)}, env=env_for(tmp_path, project, sandbox=False))
    assert r.returncode == 0
    assert r.stdout == ""


@needs_git
@pytest.mark.parametrize(
    "url", ["git@github.com:o/r.git", "ssh://git@github.com/o/r.git"], ids=["scp", "ssh"]
)
def test_ssh_remote_warned_when_sandboxed(tmp_path, project, url):
    add_remote(project, url)
    r = run_hook(HOOK, {"cwd": str(project)}, env=env_for(tmp_path, project, sandbox=True))
    assert r.returncode == 0
    assert "HTTPS" in r.stdout


@needs_git
def test_https_remote_not_warned(tmp_path, project):
    add_remote(project, "https://github.com/o/r.git")
    r = run_hook(HOOK, {"cwd": str(project)}, env=env_for(tmp_path, project, sandbox=True))
    assert r.returncode == 0
    assert "HTTPS" not in r.stdout
    if not sys.platform.startswith("linux"):
        assert r.stdout == ""


@needs_git
def test_ssh_remote_ignored_without_sandbox(tmp_path, project):
    add_remote(project, "git@github.com:o/r.git")
    r = run_hook(HOOK, {"cwd": str(project)}, env=env_for(tmp_path, project, sandbox=False))
    assert r.stdout == ""


def test_broken_settings_still_exit_zero(tmp_path, project):
    env = env_for(tmp_path, project, sandbox=True)
    (tmp_path / "claude-home" / "settings.json").write_text("{not json", encoding="utf-8")
    r = run_hook(HOOK, "not json", env=env)
    assert r.returncode == 0
