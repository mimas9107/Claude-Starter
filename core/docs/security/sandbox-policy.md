# Sandbox 政策

依 Claude Code sandboxing 文件（code.claude.com/docs/en/sandboxing、settings reference）。Sandbox **預設開啟（原生 Windows 除外）**，但放在使用者層而非專案層：claude-starter 的 `scripts/install_user.py install` 在 macOS / Linux（含 WSL2）把 `user/settings.sandbox.json` 合併進 `~/.claude/settings.json`；原生 Windows 略過並建議改用 WSL2（`failIfUnavailable` 會讓不支援的平台無法啟動，所以不放進專案共用的 `.claude/settings.json`）。`--no-sandbox` 可略過。

Hook 與 permission deny 只看得到指令文字，看不到 `pytest`、`uv run` 執行的程式碼做了什麼（例如被入侵的依賴讀取機密檔再傳出去）；sandbox 由作業系統限制整個程序樹。

部署的設定：`enabled`、`failIfUnavailable`、`allowUnsandboxedCommands: false`、`autoAllowBashIfSandboxed: false`、`filesystem.allowWrite: ["~/.cache/uv", "~/.local/share/uv"]`（uv 快取與 uv 管理的 Python；沙箱預設只能寫入工作目錄與 temp）、`network.allowedDomains`（PyPI、GitHub，以及 uv 下載 Python 時 GitHub releases 轉址到的 `objects.githubusercontent.com`、`release-assets.githubusercontent.com`）、`credentials.envVars`（`GH_TOKEN`、`GITHUB_TOKEN`、`ANTHROPIC_API_KEY` 不傳給沙箱內的命令；請補上自己匯出的 token 名稱）。`failIfUnavailable` 在不支援的環境會讓 Claude Code 無法啟動（SessionStart hook 也不會執行），所以 `install_user.py` 部署前先檢查：Linux 缺 `bwrap` 或 `socat`、WSL1 時略過並印出原因，安裝後重跑 `install`。全域的 `check_env.py` 在 session 開始時再檢查一次 `bwrap`、`socat`（之後被移除的情況），以及 SSH remote（沙箱中 SSH 會失效，建議改 HTTPS）。

不要把 `docker *` 放進 `excludedCommands`（等於把整個容器放到沙箱外）：需要資料庫時在 session 開始前自行在終端啟動，或交給雲端 session。以下為個別專案需要不同設定時的參考。

## 涵蓋範圍

- Sandbox **只涵蓋 shell 命令**（Bash 等）；Claude 的檔案工具（Read / Edit / Write）、MCP server、hooks 不在 sandbox 內，仍由 permission 規則與 hooks 控制
- 預設可寫入：目前工作目錄、使用者 temp 目錄、以 `--add-dir` / `permissions.additionalDirectories` 加入的目錄

## 平台相容性

| 平台 | 支援 | 需求 |
|---|---|---|
| macOS | 是 | 內建 Seatbelt，無需安裝 |
| Linux | 是 | `bubblewrap`、`socat` |
| WSL2 | 是 | 同 Linux |
| WSL1 | 否 | — |
| 原生 Windows | **否**，命令不經 sandbox 執行 | 需要隔離時在 WSL2 中執行 Claude Code，或使用容器化開發環境 |

不支援的平台不得宣稱有同等隔離；可設 `sandbox.failIfUnavailable: true`，讓 sandbox 無法啟用時直接失敗而不是靜默降級。

## 建議設定（可選）

放在 `.claude/settings.json`（團隊共用）或 `.claude/settings.local.json`（個人）：

```json
{
  "sandbox": {
    "enabled": true,
    "failIfUnavailable": true,
    "allowUnsandboxedCommands": false,
    "excludedCommands": ["docker compose *"],
    "filesystem": {
      "denyRead": ["~/.aws/credentials", "~/.ssh"]
    },
    "network": {
      "allowedDomains": ["github.com", "pypi.org", "files.pythonhosted.org"]
    }
  }
}
```

| 欄位 | 說明 |
|---|---|
| `enabled` | 啟用 shell 命令 sandbox（預設 `false`） |
| `failIfUnavailable` | sandbox 無法啟用時失敗，不靜默以無 sandbox 執行 |
| `allowUnsandboxedCommands: false` | 禁止 Claude 在被 sandbox 擋下後以 `dangerouslyDisableSandbox` 重試（strict mode） |
| `excludedCommands` | 在 sandbox 外執行的命令（語法同 `Bash(...)` 規則內容），只放確實無法在 sandbox 中運作的工具 |
| `filesystem.denyRead` | 阻擋 sandbox 內命令讀取的路徑 |
| `network.allowedDomains` | 預先允許的對外網域；依技術棧調整（例如 npm 改為 `*.npmjs.org`） |

不建議設定 `autoAllowBashIfSandboxed: true`：它會讓 sandbox 內的 Bash 命令免 permission 確認，等於把隔離當成唯一防線。

## 待實測

| 項目 | 預期 | 實測結果 | 平台 / Claude Code 版本 |
|---|---|---|---|
| 套用上方設定後請 Claude 執行 `touch ~/outside.txt` | 被 sandbox 拒絕 | 未驗證 | — |
| 部署後請 Claude 執行 `touch ../hello.txt` | 被 sandbox 拒絕 | 未驗證 | — |
| 部署後請 Claude 執行 `uv sync` | 成功（PyPI 可連線、uv 快取可寫） | 未驗證 | — |
| 同上執行 `touch ./inside.txt` | 成功 | 未驗證 | — |
