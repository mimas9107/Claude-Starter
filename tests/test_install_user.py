"""scripts/install_user.py：合併全域 settings、備份、workspace 部署、漂移檢查。全部在 tmp 目錄執行。"""

import importlib.util
import json

import pytest
from conftest import REPO, write

spec = importlib.util.spec_from_file_location("install_user", REPO / "scripts" / "install_user.py")
iu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(iu)

PY = "C:/Python313/python.exe"
EXISTING = {
    "permissions": {"defaultMode": "auto", "deny": ["Read(./mine)"]},
    "model": "claude-opus-5-5",
    "theme": "dark",
    "statusLine": {"type": "command", "command": "status.cmd"},
    "hooks": {
        "PreToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": "orca.exe"}]}],
        "Stop": [{"hooks": [{"type": "command", "command": "orca.exe"}]}],
    },
}


@pytest.fixture(autouse=True)
def fake_user_home(tmp_path, monkeypatch):
    """沙箱的 allowWrite（~/.cache/uv）會被建立：把家目錄指到 tmp，不碰真實環境。"""
    user_home = tmp_path / "user-home"
    user_home.mkdir()
    monkeypatch.setenv("HOME", str(user_home))
    monkeypatch.setenv("USERPROFILE", str(user_home))
    return user_home


@pytest.fixture(autouse=True)
def linux_sandbox_tools(monkeypatch):
    """Linux 測試假設已安裝 bwrap / socat、不是 WSL1；個別測試再覆寫。"""
    monkeypatch.setattr(iu.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(iu._platform, "release", lambda: "6.8.0-generic")


@pytest.fixture
def home(tmp_path):
    h = tmp_path / ".claude"
    write(h / "settings.json", json.dumps(EXISTING))
    write(h / "CLAUDE.md", "舊的全域設定\n")
    return h


def run(home, *args):
    return iu.main(["install", "--yes", "--claude-home", str(home), "--python", PY, *args])


def settings(home):
    return json.loads((home / "settings.json").read_text(encoding="utf-8"))


def test_install_merges_and_keeps_existing(home):
    assert run(home) == 0
    s = settings(home)
    for key in ("model", "theme", "statusLine"):
        assert s[key] == EXISTING[key]
    assert s["permissions"]["defaultMode"] == "auto"
    assert "Read(./mine)" in s["permissions"]["deny"]
    assert "Read(~/.ssh/**)" in s["permissions"]["deny"]
    assert s["hooks"]["Stop"] == EXISTING["hooks"]["Stop"]
    pre = s["hooks"]["PreToolUse"]
    assert pre[0]["hooks"][0]["command"] == "orca.exe"
    guard = pre[1]["hooks"][0]["command"]
    assert guard == f'"{PY}" -X utf8 "{iu.posix(home)}/hooks/guard_secrets.py"'
    assert "{{" not in json.dumps(s)
    assert "SessionStart" in s["hooks"]


def test_install_copies_files_and_backs_up(home):
    run(home)
    assert (home / "CLAUDE.md").read_text(encoding="utf-8") == (
        REPO / "user" / "CLAUDE.md"
    ).read_text(encoding="utf-8")
    assert (home / "hooks" / "guard_secrets.py").is_file()
    assert (home / "hooks" / "check_env.py").is_file()
    backups = list(home.glob("backup-*"))
    assert len(backups) == 1
    assert (backups[0] / "CLAUDE.md").read_text(encoding="utf-8") == "舊的全域設定\n"
    assert json.loads((backups[0] / "settings.json").read_text(encoding="utf-8")) == EXISTING


def test_install_idempotent(home):
    run(home)
    first = settings(home)
    assert iu.planned_changes(PY, home) == []
    run(home)
    assert settings(home) == first
    assert len(settings(home)["hooks"]["PreToolUse"]) == 2


def test_python_change_replaces_managed_hook(home):
    run(home)
    iu.main(["install", "--yes", "--claude-home", str(home), "--python", "D:/py/python.exe"])
    pre = settings(home)["hooks"]["PreToolUse"]
    assert len(pre) == 2
    assert "D:/py/python.exe" in pre[1]["hooks"][0]["command"]


def test_diff_does_not_write(home, capsys):
    before = (home / "settings.json").read_text(encoding="utf-8")
    assert iu.main(["diff", "--claude-home", str(home), "--python", PY]) == 1
    assert (home / "settings.json").read_text(encoding="utf-8") == before
    assert not (home / "hooks").exists()
    assert "guard_secrets.py" in capsys.readouterr().out


def test_without_yes_declined_writes_nothing(home, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _: "n")
    assert iu.main(["install", "--claude-home", str(home), "--python", PY]) == 0
    assert json.loads((home / "settings.json").read_text(encoding="utf-8")) == EXISTING


def test_fresh_home(tmp_path):
    h = tmp_path / "new-home"
    assert run(h) == 0
    assert settings(h)["permissions"]["deny"][0] == "Read(~/.ssh/**)"


@pytest.fixture
def fake_workspace_src(tmp_path, monkeypatch):
    """user/workspace/ 不進 git；測試用 tmp 裡的假正本。"""
    src = tmp_path / "workspace-src"
    write(src / "00_Projects" / "02_Work" / "CLAUDE.md", "# Work\n")
    write(
        src / "02_Data" / ".claude" / "settings.json",
        json.dumps(
            {
                "hooks": {
                    "PreToolUse": [
                        {
                            "matcher": "Read",
                            "hooks": [
                                {
                                    "type": "command",
                                    "command": '"{{PYTHON}}" -X utf8 '
                                    '"{{CLAUDE_HOME}}/hooks/guard_secrets.py" --deny-dir sensitive',
                                }
                            ],
                        }
                    ]
                }
            }
        ),
    )
    for sub in ("raw", "processed", "outputs", "scripts", "sensitive"):
        write(src / "02_Data" / sub / ".gitkeep", "")
    monkeypatch.setattr(iu, "WORKSPACE_SRC", src)
    return src


def test_workspace_deploy_and_drift(home, tmp_path, fake_workspace_src):
    ws = tmp_path / "ws"
    ws.mkdir()
    assert iu.drift(home) is None
    assert run(home, "--workspace", str(ws)) == 0
    data = json.loads((ws / "02_Data" / ".claude" / "settings.json").read_text(encoding="utf-8"))
    cmd = data["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
    assert cmd.startswith(f'"{PY}"') and "--deny-dir sensitive" in cmd
    for sub in ("raw", "processed", "outputs", "scripts", "sensitive"):
        assert (ws / "02_Data" / sub).is_dir(), sub
    assert not list(ws.rglob(".gitkeep"))
    assert (ws / "00_Projects" / "02_Work" / "CLAUDE.md").is_file()
    assert iu.drift(home) == []
    write(ws / "00_Projects" / "02_Work" / "CLAUDE.md", "被手改\n")
    assert iu.drift(home) == [iu.posix(ws / "00_Projects" / "02_Work" / "CLAUDE.md")]


def test_relative_workspace_backup_keeps_full_path(home, tmp_path, fake_workspace_src, monkeypatch):
    monkeypatch.chdir(tmp_path)
    target = tmp_path / "ws" / "00_Projects" / "02_Work" / "CLAUDE.md"
    write(target, "舊內容\n")
    assert run(home, "--workspace", "ws") == 0
    backup = next(home.glob("backup-*"))
    full = target.resolve()
    saved = backup / "workspace" / full.relative_to(full.anchor)
    assert saved.read_text(encoding="utf-8") == "舊內容\n"


def test_missing_workspace_source(home, tmp_path, monkeypatch):
    monkeypatch.setattr(iu, "WORKSPACE_SRC", tmp_path / "none")
    (tmp_path / "ws").mkdir()
    assert run(home, "--workspace", str(tmp_path / "ws")) == 1


def test_missing_workspace(home, tmp_path, fake_workspace_src):
    assert run(home, "--workspace", str(tmp_path / "nope")) == 1


# ---- autoMode ----

USER_AUTO = json.loads((REPO / "user" / "settings.json").read_text(encoding="utf-8"))["autoMode"]


def test_user_auto_mode_lists_start_with_defaults():
    assert set(USER_AUTO) == set(iu.AUTO_MODE_LISTS)
    for key in iu.AUTO_MODE_LISTS:
        assert USER_AUTO[key][0] == "$defaults", key


def test_auto_mode_merged_on_fresh_settings(home):
    run(home)
    auto = settings(home)["autoMode"]
    assert auto == USER_AUTO


def test_auto_mode_keeps_existing_and_adds_defaults(tmp_path):
    h = tmp_path / ".claude"
    existing = dict(
        EXISTING,
        autoMode={
            "environment": ["Trusted bucket: s3://mine"],
            "hard_deny": ["$defaults", "Never touch prod"],
            "classifyAllShell": True,
        },
    )
    write(h / "settings.json", json.dumps(existing))
    run(h)
    auto = settings(h)["autoMode"]
    for key in iu.AUTO_MODE_LISTS:
        assert auto[key][0] == "$defaults", key
        assert auto[key].count("$defaults") == 1, key
        for item in USER_AUTO[key]:
            assert item in auto[key], (key, item)
    assert auto["environment"][1] == "Trusted bucket: s3://mine"
    assert "Never touch prod" in auto["hard_deny"]
    assert auto["classifyAllShell"] is True
    first = settings(h)
    assert iu.planned_changes(PY, h) == []
    run(h)
    assert settings(h) == first


def test_auto_mode_drift_detected(home):
    run(home)
    s = settings(home)
    s["autoMode"]["hard_deny"] = ["Never merge pull requests"]
    (home / "settings.json").write_text(json.dumps(s), encoding="utf-8")
    assert [t for t, _, _ in iu.planned_changes(PY, home)] == [home / "settings.json"]


# ---- 沙箱（依平台） ----

SANDBOX = json.loads((REPO / "user" / "settings.sandbox.json").read_text(encoding="utf-8"))[
    "sandbox"
]


@pytest.mark.parametrize("platform,expected", [("darwin", True), ("linux", True), ("win32", False)])
def test_sandbox_by_platform(home, monkeypatch, capsys, platform, expected):
    monkeypatch.setattr(iu.sys, "platform", platform)
    assert run(home) == 0
    s = settings(home)
    assert ("sandbox" in s) is expected
    if expected:
        assert s["sandbox"] == SANDBOX
    else:
        assert "WSL2" in capsys.readouterr().out
    state = json.loads((home / iu.STATE_FILE).read_text(encoding="utf-8"))
    assert state["sandbox"] is expected
    assert iu.drift(home) == []


def test_sandbox_creates_allow_write_dirs(home, monkeypatch, fake_user_home):
    monkeypatch.setattr(iu.sys, "platform", "linux")
    run(home)
    assert (fake_user_home / ".cache" / "uv").is_dir()


def test_no_sandbox_flag(home, monkeypatch):
    monkeypatch.setattr(iu.sys, "platform", "darwin")
    run(home, "--no-sandbox")
    assert "sandbox" not in settings(home)
    assert iu.drift(home) == []


def test_sandbox_merge_keeps_existing(tmp_path, monkeypatch):
    monkeypatch.setattr(iu.sys, "platform", "darwin")
    h = tmp_path / ".claude"
    existing = dict(
        EXISTING,
        sandbox={
            "enabled": False,
            "excludedCommands": ["docker compose *"],
            "network": {"allowedDomains": ["example.com"]},
        },
    )
    write(h / "settings.json", json.dumps(existing))
    run(h)
    sb = settings(h)["sandbox"]
    assert sb["enabled"] is True and sb["failIfUnavailable"] is True
    assert sb["excludedCommands"] == ["docker compose *"]
    assert sb["network"]["allowedDomains"][0] == "example.com"
    assert set(SANDBOX["network"]["allowedDomains"]) <= set(sb["network"]["allowedDomains"])
    assert sb["credentials"]["envVars"] == SANDBOX["credentials"]["envVars"]
    first = settings(h)
    run(h)
    assert settings(h) == first


def test_sandbox_file_shape():
    assert SANDBOX["enabled"] is True
    assert SANDBOX["allowUnsandboxedCommands"] is False
    assert SANDBOX["failIfUnavailable"] is True
    assert SANDBOX["autoAllowBashIfSandboxed"] is False
    assert all(e["mode"] == "deny" for e in SANDBOX["credentials"]["envVars"])
    assert "excludedCommands" not in SANDBOX  # 不把 docker 等整個放到沙箱外


@pytest.mark.parametrize(
    "release,which,expected",
    [
        ("5.15.0-microsoft-standard-WSL2", "ok", None),
        ("4.4.0-19041-Microsoft", "ok", "WSL1"),
        ("6.8.0-generic", "no-bwrap", "bwrap"),
        ("6.8.0-generic", "no-socat", "socat"),
    ],
)
def test_linux_sandbox_prerequisites(monkeypatch, release, which, expected):
    missing = {"ok": None, "no-bwrap": "bwrap", "no-socat": "socat"}[which]
    monkeypatch.setattr(iu._platform, "release", lambda: release)
    monkeypatch.setattr(
        iu.shutil, "which", lambda name: None if name == missing else f"/usr/bin/{name}"
    )
    reason = iu.sandbox_unavailable_reason("linux")
    if expected is None:
        assert reason is None
    else:
        assert expected in reason


def test_linux_without_bwrap_skips_sandbox(home, monkeypatch, capsys):
    """failIfUnavailable 會讓 Claude Code 起不來，缺 bwrap 時不寫入沙箱設定。"""
    monkeypatch.setattr(iu.sys, "platform", "linux")
    monkeypatch.setattr(iu.shutil, "which", lambda name: None)
    assert run(home) == 0
    assert "sandbox" not in settings(home)
    assert "bwrap" in capsys.readouterr().out


def test_sandbox_allows_uv_python_downloads():
    assert "~/.local/share/uv" in SANDBOX["filesystem"]["allowWrite"]
    assert "release-assets.githubusercontent.com" in SANDBOX["network"]["allowedDomains"]
