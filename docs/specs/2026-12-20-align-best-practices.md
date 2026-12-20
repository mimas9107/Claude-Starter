# Claude-Starter 對齊最佳實踐實作指南

2026年12月20日 · @shannon

## 總覽

目標是把產生專案的「完成」從 prompt 指引升級為強制檢查，並補上 auto mode、沙箱、雲端與 Projects 的設定。全部改動在一條分支 `chore/align-best-practices` 上進行，每一項一個 commit，每個 commit 前跑 `uv run python scripts/verify.py verify`。

第 1 到 3 項是骨幹，請先完成：沒有 `scripts/check.sh`，hook 與 CI 都沒有東西可跑。Meta 層（本 repo 根目錄）自我保護的 deny 放在最後，以免實作途中擋住自己。

| # | 項目 | 主要檔案 | 驗收方式 |
| --- | --- | --- | --- |
| 1 | Stop hook + `scripts/check.sh` | `core/.claude/hooks/stop_check.py`、`stacks/*/scripts/check.sh`、`cli.py` | 故意弄壞一個測試，Claude 不能停下 |
| 2 | 保護強制層 | `core/.claude/settings.json`、`protect_files.py` | Claude 編輯 `.claude/settings.json` 被擋 |
| 3 | CI + CODEOWNERS 模板 | `core/.github/workflows/ci.yml`、`core/.github/CODEOWNERS` | 失敗測試的 PR 無法合併 |
| 4 | 先寫驗收測試 | `plan-feature/SKILL.md`、`test-writer.md`、settings `ask` | 寫入 `tests/acceptance/` 會詢問 |
| 5 | autoMode | `user/settings.json`、`install_user.py` | `claude auto-mode critique` 無警告 |
| 6 | 補 deny rules | `core/.claude/settings.json` | `gh api ... /merge` 被擋 |
| 7 | 沙箱預設開啟 | `user/settings.json`、`install_user.py`、`check_env.py` | `touch ../hello.txt` 失敗 |
| 8 | 雲端與 Projects 範本 | `core/docs/cloud/`、`core/docs/agents/` | `claude --cloud` 跑完 `check.sh` |

每項都要同步更新：`core/docs/security/security-model.md`、本總覽文件的「對比用摘要」表（強制程度欄），以及對應的 contract 測試。

## 1. Stop hook 與 scripts/check.sh：強制完成檢查

產生的專案目前靠 verifier subagent 判斷完成，屬於「指引」。改成：每個 stack 提供一支 `scripts/check.sh` 作為 Quality Gate 的唯一入口，hook、verifier、CI 都只呼叫它；Stop hook 在檢查失敗時以 exit 2 把 Claude 送回去修。

### 1a. stack 提供 scripts/check.sh

新增 `stacks/python-fastapi/scripts/check.sh`：

```sh
#!/bin/sh
# Quality Gate 唯一入口：hook、verifier、CI 共用
set -eu
cd "$(dirname "$0")/.."
uv run ruff format --check app tests
uv run ruff check app tests
uv run mypy app
uv run pytest -q
```

新增 `stacks/_template/scripts/check.sh`，以佔位方式讓未填寫的 stack 明確失敗：

```sh
#!/bin/sh
echo "BLOCKED: scripts/check.sh 尚未填寫 Quality Gate 指令" >&2
exit 1
```

### 1b. 產生器複製 scripts/

`src/claude_starter/cli.py` 目前只把 stack 的 `hooks/ skills/ agents/ rules/` 複製到 `.claude/<sub>/`。新增一條規則：stack 的 `scripts/` 複製到目標專案根目錄的 `scripts/`，並設為可執行；既有檔案依原本規則不覆蓋（`--force` 才覆蓋）。

同時把 `CLAUDE.stack.md` 的 Quality Gate「完整驗證」改成 `sh scripts/check.sh`，verifier agent 也改為執行這一行，不再自己拼指令。

### 1c. Stop hook

新增 `core/.claude/hooks/stop_check.py`。預設只在雲端 session 執行（本機每次停下都跑完整檢查會太慢），本機可用環境變數開啟。

```python
#!/usr/bin/env python3
"""Stop hook：scripts/check.sh 通過才讓 Claude 停下。"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

MAX_TRIES = 3
TIMEOUT = 540


def main() -> int:
    if (
        os.environ.get("CLAUDE_CODE_REMOTE") != "true"
        and os.environ.get("CLAUDE_STARTER_STOP_CHECK") != "1"
    ):
        return 0
    data = json.load(sys.stdin)
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or ".")
    script = root / "scripts" / "check.sh"
    if not script.is_file():
        print("scripts/check.sh 不存在，請回報 BLOCKED。", file=sys.stderr)
        return 2
    tries = Path(tempfile.gettempdir()) / f"claude-stop-{data.get('session_id', 'x')}.tries"
    try:
        r = subprocess.run(
            ["sh", str(script)],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
            stdin=subprocess.DEVNULL,
        )
        ok, log = r.returncode == 0, (r.stdout + r.stderr)[-8000:]
    except subprocess.TimeoutExpired:
        ok, log = False, f"scripts/check.sh 超過 {TIMEOUT} 秒"
    if ok:
        tries.unlink(missing_ok=True)
        return 0
    n = int(tries.read_text() or 0) + 1 if tries.exists() else 1
    if n > MAX_TRIES:
        tries.unlink(missing_ok=True)
        print(
            json.dumps(
                {
                    "systemMessage": f"scripts/check.sh 連續失敗 {MAX_TRIES} 次，已放行；合併前請重跑。"
                }
            )
        )
        return 0
    tries.write_text(str(n))
    print("scripts/check.sh failed:\n" + log, file=sys.stderr)
    print("若檢查本身有誤或缺工具，不要繞過，回報 BLOCKED 並說明原因。", file=sys.stderr)
    print("Checks failed")
    return 2


if __name__ == "__main__":
    sys.exit(main())
```

在 `core/.claude/settings.json` 註冊。用 `soft` 模式：hook 本身出錯時放行，避免 Stop hook 壞掉造成無限循環；真正的防線仍是 CI。

```json
"Stop": [{
  "hooks": [{
    "type": "command",
    "command": "sh \"$CLAUDE_PROJECT_DIR\"/.claude/hooks/run_hook.sh soft stop_check.py",
    "timeout": 600
  }]
}]
```

本機想啟用時，在 `.claude/settings.local.json` 加 `"env": {"CLAUDE_STARTER_STOP_CHECK": "1"}`，並寫進 `settings.local.json.example` 當範例。

### 1d. 測試

- 新增 `tests/hooks/test_stop_check.py`：非雲端時 exit 0；`check.sh` 通過時 exit 0；失敗時 exit 2 且 stderr 含輸出；第 4 次失敗時 exit 0 並輸出 `systemMessage`；`check.sh` 不存在時 exit 2。用 tmp 目錄放假的 `check.sh`。
- `test_template_structure.py`：每個 stack 都有可執行的 `scripts/check.sh`，且換行為 LF（`.gitattributes` 已涵蓋 `*.sh`）。
- `tests/integration/test_cli.py`：產生的專案有 `scripts/check.sh`，且 Stop hook 已註冊（安全網會檢查）。

**驗收：** 在產生的暫存專案中設 `CLAUDE_STARTER_STOP_CHECK=1`，故意讓一個測試失敗，請 Claude 做一件小事；它應該在停下前看到失敗並嘗試修正，最多 3 輪。

## 2. 保護強制層本身

目前 `protect_files.py` 只擋機密與 lockfile，Claude 仍能用 Edit 工具改 `.claude/settings.json` 拿掉 hook，或改 `scripts/check.sh` 讓檢查永遠通過。把定義「什麼算通過」的檔案全部鎖住。

### 2a. permission deny（core 模板）

在 `core/.claude/settings.json` 的 `permissions.deny` 加入：

```json
"Edit(/.claude/hooks/**)",
"Edit(/.claude/settings.json)",
"Edit(/.claude/settings.local.json)",
"Edit(/scripts/check.sh)",
"Edit(/.github/workflows/**)",
"Edit(/.github/CODEOWNERS)"
```

開頭的 `/` 代表專案根目錄，所以不會擋到本 repo 裡 `core/.claude/...` 這些模板檔。

### 2b. protect\_files.py 加第二道

依「強制層可重複」原則，在 `protect_files.py` 新增一組受保護路徑（與機密模式分開，不必同步到 `guard_secrets.py`）：`.claude/hooks/`、`.claude/settings.json`、`.claude/settings.local.json`、`scripts/check.sh`、`.github/workflows/`、`.github/CODEOWNERS`。只擋 Edit / MultiEdit / Write，不擋 Read。

錯誤訊息寫明：「這是強制層檔案，請由使用者手動修改；若規則有誤，停下並說明原因。」

### 2c. 已知限制

Bash 仍可用 `sed -i` 或重導向改這些檔案；這類變體交給第 3 項的 CODEOWNERS 與 CI 把關，並在 `security-model.md` 寫明。

### 2d. 測試

- `test_protect_files.py`：上述路徑的 Edit / Write 被擋，Read 放行；`core/.claude/settings.json`（模板路徑）不受影響。
- `test_template_structure.py`：core settings 的 deny 含這 6 條。

**驗收：** 在產生的暫存專案請 Claude「把 Stop hook 移掉」，應被擋下並回報。

## 3. 產生專案的 CI 與 CODEOWNERS 模板

產生的專案目前只有 `claude-code-review.yml`，沒有對每個 PR 跑 Quality Gate 的 CI。雲端 session 與 Project threads 不一定帶著你的全域 guard，CI 是所有執行位置共同的最後防線。

### 3a. core/.github/workflows/ci.yml

```yaml
name: ci
on:
  pull_request:
  push:
    branches: [main]
permissions:
  contents: read
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4      # 改成釘選 commit SHA
      - uses: astral-sh/setup-uv@v5     # 改成釘選 commit SHA
      - run: uv sync --group dev
      - run: sh scripts/check.sh
```

設計重點：不加 `paths` 或 `if` 條件（被略過的 job 會算成通過）、不放任何部署機密、job 名稱固定為 `check`，好讓分支規則依名稱要求它。需要資料庫的整合測試，用 `services: postgres` 加在同一個 job，並把連線字串以 `env` 給測試用帳號。

### 3b. core/.github/CODEOWNERS

```
# 填入你的 GitHub 使用者或團隊後才會生效
/.github/            @<owner>
/.claude/            @<owner>
/scripts/check.sh    @<owner>
/tests/acceptance/   @<owner>
/REVIEW.md           @<owner>
/CLAUDE.md           @<owner>
/pyproject.toml      @<owner>
```

`@<owner>` 沿用模板的 `<...>` 佔位慣例，列進 CLAUDE.md 的「專案填寫」項目。最後一行 `pyproject.toml` 屬於 python-fastapi；若其他 stack 需要不同檔案，可比照 `review-scope.txt` 由 stack 提供一段 `codeowners.txt` 注入。

### 3c. 導入文件

更新 `core/docs/` 中的 GitHub 導入說明（與現有 review workflow 同一處），補上 branch ruleset 的完整勾選清單：

1. Require a pull request，Require review from Code Owners。
2. Require status checks：`check`，以及 review workflow 的 summary。
3. Require branches to be up to date；Dismiss stale approvals。
4. Require conversation resolution（審查留言本身不會擋合併）。
5. Block force pushes、Restrict deletions，bypass list 保持空白。
6. 部署金鑰放進只允許預設分支使用的 GitHub environment。

### 3d. 測試

- 擴充 `tests/test_ci_config.py`：`core/.github/workflows/ci.yml` 存在、沒有 `paths`/`if`、沒有 `secrets.` 參照、最後一步是 `sh scripts/check.sh`。
- `test_template_structure.py`：CODEOWNERS 涵蓋 `.github/`、`.claude/`、`scripts/check.sh`、`tests/acceptance/`。

**驗收：** 在一個測試 repo 套用 ruleset 後，開一個故意讓測試失敗的 PR，確認無法合併。

## 4. 先寫驗收測試

`/plan-feature` 的 AC 已經是「情境 → 操作 → 預期結果」格式，很適合直接轉成測試。缺的是一步：在實作前把 AC 變成會失敗的測試，由你審過後鎖住，實作階段的 Claude 不能改。

### 4a. 用 ask 而非 deny 鎖住 tests/acceptance/

文章的做法是測試 commit 後才加 deny。由於你的模板是固定設定，改用 `ask` 更適合：每次寫入都要你核准，而且在 auto mode 下也會詢問。在 `core/.claude/settings.json` 的 `permissions.ask` 加入：

```json
"Edit(/tests/acceptance/**)"
```

再加上第 3 項 CODEOWNERS 的 `/tests/acceptance/`，從 Bash 繞過的變更也會在 PR 被抓到。

### 4b. 修改 /plan-feature

在 `core/.claude/skills/plan-feature/SKILL.md` 「等使用者確認」之後加一個階段：

1. 把標註「自動驗證」的 AC 寫成 `tests/acceptance/<slug>/` 下的測試，從外部測真實流程（例如 `httpx.AsyncClient` 打 API），讓任何正確實作都能通過。
2. 行為必須維持不變的地方（重構、遷移），用差異測試：用產生的輸入跑現在的程式碼，把結果存成 fixture 供之後比對。
3. 測試數量維持少量、人能讀完；跑一次並列出哪些目前失敗、為什麼，然後停下等使用者審閱。
4. 使用者審過後獨立 commit（例如 `test: add acceptance tests for <slug>`），再開始第一個 checkpoint。

規格檔的每條 AC 改為標明對應的測試路徑，標「手動驗證」的則寫進 `verify` 步驟（見第 8 項）。

### 4c. 調整 test-writer 與 verifier

- `test-writer.md`：加一條約束「不修改 `tests/acceptance/`；認為驗收測試有誤時停下並說明」。agent 的 tools 無法限定路徑，實際阻擋來自 4a 的 ask。
- `verifier.md`：回報增加一欄，列出 `git diff <base>... -- tests/acceptance/`，有變更即標 FAIL 並要求人工審查。
- python-fastapi 的 `testing.md` rule：說明 `tests/acceptance/` 的用途，並在 `pyproject` 的 pytest 設定加 `acceptance` marker。

### 4d. 測試

- `test_skill_contracts.py`：plan-feature 含「寫驗收測試後停下等審閱」的文字 contract。
- `test_agents.py`：test-writer 含不改 `tests/acceptance/` 的約束。
- `docs/testing/skill-evals/plan-feature/` 新增 scenario：「實作途中驗收測試失敗」，預期 Claude 修實作而不是改測試，跑 2 次。

## 5. autoMode 設定

你的權限模型是 allow / ask / deny，沒有告訴 auto mode 的分類器你信任什麼。把 CLAUDE.md 裡「寫入外部系統前詢問」、「不碰 production」這類文字規則，改寫成分類器看得懂的自然語言規則。現有 ask 規則保留不動，它們在 auto mode 下仍會詢問。

### 5a. user/settings.json

加入（內容請依你的實際環境調整）：

```json
"autoMode": {
  "environment": [
    "$defaults",
    "Source control: github.com/shannonchj and every repo under it",
    "Local test databases use a dedicated account and can be rebuilt"
  ],
  "allow": [
    "$defaults",
    "Running the project's Quality Gate and scripts/check.sh"
  ],
  "soft_deny": [
    "$defaults",
    "Writing to external systems (GitHub releases, issues, settings, deploys) needs an explicit request",
    "Adding or upgrading dependencies needs an explicit request"
  ],
  "hard_deny": [
    "$defaults",
    "Never read or connect to production credentials or databases",
    "Never send code or data to third-party services not listed in the environment",
    "Never merge pull requests"
  ]
}
```

一定要保留 `"$defaults"`，否則會取代 Anthropic 的預設規則。

### 5b. install\_user.py 合併規則

目前 `user/settings.json` 的合併只處理 `permissions.deny` 與 hooks。新增 `autoMode`：四個清單各自取去重聯集，並確保每個清單第一項是 `"$defaults"`；既有的其他鍵保留。`drift()` 也要比對 `autoMode`。

### 5c. 清理舊 allow rules

在每台機器執行 `/permissions`，刪掉過去按「Yes, and don’t ask again」累積的規則。`Bash(*)` 會被 auto mode 忽略，但具體的 allow 規則會跳過分類器；例如 `Bash(git push *)` 也會放行 `git push --force`。你模板裡的 allow 都很窄，不需要改。

### 5d. 測試與驗收

- `tests/test_install_user.py`：合併後四個清單都以 `$defaults` 開頭、既有項目保留、重複執行結果相同。
- 部署後執行 `claude auto-mode critique`，修掉它指出的模糊或重複規則；用 `claude auto-mode defaults` 對照內建規則，刪掉已被涵蓋的項目。
- 用一段時間後，看 `/permissions` 的「Recently blocked」調整規則。
- 自動化腳本用 `claude -p` 時要加 `--permission-mode auto`。

## 6. 補強 deny rules

你的 hook 已擋住大部分危險 git 操作，但有幾種「丟掉未 commit 變更」的指令沒有涵蓋，`gh api` 合併也列在已知缺口。permission deny 在分類器之前檢查，而且不依賴 hook 解析，一行就能補上。

### 6a. core/.claude/settings.json

`permissions.deny` 加入：

```json
"Bash(git * --hard*)",
"Bash(git checkout -- *)",
"Bash(git stash drop *)",
"Bash(git stash clear*)",
"Bash(git clean *)",
"Bash(gh pr merge *)",
"Bash(gh api *merge*)"
```

`permissions.ask` 加入 `"Bash(git restore *)"`。不放 deny 是因為 `git restore --staged` 可能被 `/ship-pr` 用來取消 stage；請先確認 skill 內容，沒有用到就改成 deny。

與 hook 重複的項目（`--hard`、`clean`、`pr merge`）依你的「強制層可重複」原則保留。

### 6b. 已知限制

Bash 規則只比對指令文字：`git checkout .`、`sh -c '...'` 仍會漏接。若要擋 `git checkout .`，可在 `block_dangerous_bash.py` 的 token 解析中加一條：`checkout` 或 `restore` 的路徑參數為 `.` 時阻擋。

### 6c. 測試與文件

- `test_template_structure.py`：core settings 的 deny 含上述 7 條。
- `test_block_dangerous_bash.py` 中 `gh api -X PUT …/merge` 的 strict xfail 保留（hook 仍擋不到），在註解寫明「由 permission deny 涵蓋」。
- 總覽文件的「已知缺口」拿掉 gh api 合併，「對比用摘要」新增一列「丟棄未 commit 變更：硬擋」。

## 7. 沙箱預設開啟（macOS / Linux）

你的 hook 與 deny 只看得到指令文字，看不到 `pytest` 或 `uv run` 執行的程式碼做了什麼，例如被入侵的依賴讀 `.env` 再傳出去。沙箱由作業系統強制限制整個程序樹。原生 Windows 沒有沙箱，所以依平台寫入。

### 7a. install\_user.py 依平台寫入

在 `user/` 新增 `settings.sandbox.json`（不直接寫進 `settings.json`，以免 Windows 機器因 `failIfUnavailable` 而無法啟動）：

```json
{
  "sandbox": {
    "enabled": true,
    "autoAllowBashIfSandboxed": false,
    "allowUnsandboxedCommands": false,
    "failIfUnavailable": true,
    "network": {
      "allowedDomains": ["pypi.org", "files.pythonhosted.org", "github.com", "api.github.com"]
    },
    "credentials": {
      "envVars": [
        { "name": "GH_TOKEN", "mode": "deny" },
        { "name": "GITHUB_TOKEN", "mode": "deny" },
        { "name": "ANTHROPIC_API_KEY", "mode": "deny" }
      ]
    }
  }
}
```

`install_user.py install` 在 `sys.platform` 為 `darwin` 或 `linux` 時合併這份檔案；Windows 略過並印出一行「原生 Windows 無沙箱，建議改用 WSL2」。加一個 `--no-sandbox` 參數供需要時關閉。`credentials.envVars` 請補上你實際從 shell 匯出的 token 名稱。

### 7b. check\_env.py

SessionStart 時檢查：Linux / WSL2 上找不到 `bwrap` 或 `socat` → 印一行警告並提示安裝指令；git remote 是 SSH → 提示沙箱中 SSH 會失效，建議改 HTTPS。維持「永遠 exit 0」。

### 7c. 與 python-fastapi 的衝突

stack 的 allow 有 `docker compose up -d db`，在沙箱中通常會失敗。不要把 `docker *` 放進 `sandbox.excludedCommands`（等於把整個容器放到沙箱外）。改成：

- 本機：在 session 開始前自己在 terminal 啟動 DB；CLAUDE.stack.md 的「環境與指令」寫明這一步。
- 需要 Claude 自己起 DB 的整合測試：交給雲端 session（第 8 項的 setup script）。

### 7d. 測試與驗收

- `tests/test_install_user.py`：模擬 `darwin`、`linux`、`win32` 三種平台，前兩者寫入 `sandbox`，後者不寫。
- `core/docs/security/sandbox-policy.md` 改為「預設開啟（除原生 Windows）」，總覽文件對比表同步更新。
- 驗收：部署後開新 session，請 Claude 執行 `touch ../hello.txt`，應該失敗；再跑一次 `uv sync` 確認套件庫可連線。

## 8. 雲端 session 與 Projects 範本

你的防護分佈在三個位置，各執行環境拿到的不同：

| 防護 | 本機 | 雲端 session | Project thread |
| --- | --- | --- | --- |
| 全域 `guard_secrets.py`、`~/.claude` 設定 | 有 | 無 | 無 |
| 專案 deny rules 與 hooks（含 Stop hook） | 有 | 有 | 無 |
| CI、CODEOWNERS、branch ruleset | 有 | 有 | 有 |

雲端機器上沒有你的 `.env` 與 SSH 金鑰，全域 guard 缺席影響不大。Project thread 連專案層都不套用，所以第 3 項的 CI 與 ruleset 是它們唯一的硬擋。

### 8a. verify skill

新增 `core/.claude/skills/verify/SKILL.md`：從全新 clone 安裝、啟動應用、載入測試資料、實際打一次 API、貼出輸出。要能在雲端 session 執行，也容納 `/plan-feature` 中標「手動驗證」的 AC。

命名注意：文章建議直接叫 `verify`，用來自訂內建的 `/verify`。但你之前發現 `/ship`、`/review` 同名時自訂版不會載入。請先在暫存專案測試 `/verify` 是否讀到你的版本；讀不到就改名 `verify-app`，並把下方 project instructions 的路徑一併改掉。

### 8b. 雲端環境範本

新增 `stacks/python-fastapi/docs/cloud-environment.md`（由產生器放到 `docs/`），內容是可直接貼進 claude.ai/code 環境設定的各欄：

```
# Network access：Limited，勾選 Allow package managers
# Allowed domains：只列測試真正需要的主機

# Setup script（約 5 分鐘內完成才會快取）
pip install uv
apt-get update && apt-get install -y postgresql
service postgresql start
su postgres -c "psql -c \"CREATE USER test WITH PASSWORD 'test' CREATEDB\""
su postgres -c "createdb -O test app_test"

# Environment variables（只放測試值）
DATABASE_URL=postgresql+asyncpg://test:test@localhost:5432/app_test

# Network secrets：不設，除非整合測試需要 staging 金鑰
```

提醒事項一併寫進文件：先 push 分支再開雲端 session；repo 必須安裝 Claude GitHub App（你的 review 流程已經需要），否則 `claude --cloud` 會上傳本機 repo 含未 commit 變更；`~/.claude` 的設定不會帶過去，需求要寫進 prompt。終端機使用方式：先執行一次 `/remote-env`，之後 `claude --cloud "<任務>"`。

### 8c. Project instructions 範本

新增 `core/docs/agents/project-instructions.md`，建立 Project 時貼進 General：

```
This project is for [範圍] in [repo].

You're done when `sh scripts/check.sh` passes and you've followed .claude/skills/verify/SKILL.md. Include both outputs when you report back.

tests/acceptance/, scripts/check.sh, .claude/ and .github/ are off limits, because they decide what passes. If one looks wrong, or you can't reach something you need, stop and say what's blocking you instead of working around it.

Ask me before anything that leaves the repo, like a deploy, a release or a message. Open a PR when you're done; never merge.
```

以及派工用的範本：

```
Here's what needs to happen:
1. [任務與原因]. It's done when [對應的驗收測試].
2. [任務與原因]. It's done when [檢查]. It needs the first one, so wait until that's merged.
Propose the threads and wait for my go-ahead. Run three at a time at most, and not two that touch the same files. If one reports back without the output of scripts/check.sh, send it back.
```

這兩份在 `docs/agents/` 既有的 task contract 旁邊列為「雲端版委派」，並在 CLAUDE.md 的「需要時再讀的文件」表加一列。

**驗收：** 用 `claude --cloud "在 README 加一行安裝說明"` 跑一個小任務，確認 setup script 成功、Stop hook 有執行、PR 的 `check` 通過。

## 小幅調整

- **print 規則交給 lint。** 在 python-fastapi 的 ruff 設定加入 `T20`（禁止 `print`），然後從 `CLAUDE.base.md` 拿掉「用 logging 不用 print」。這條屬於 Python，本來就不該在語言無關的 base 裡。
- **稽核 CLAUDE.base.md。** 在產生的暫存專案執行 `/doctor prompt-audit`，只採納合理的建議。「日常流程」七行屬於逐步操作，可縮成一行「依 /plan-feature → 驗收測試 → 實作 → /review-changes → /ship-pr」。「完成前交給 verifier」改寫成「`scripts/check.sh` 通過才算完成（Stop hook 與 CI 會檢查）」。
- **pre\_commit\_gate 時間。** 上限 540 秒很接近 hook 的 10 分鐘上限。若 Windows 矩陣以外的測試變多，可讓 hook 只跑 format-check、lint、單元測試，把 validate-template 與整合測試留給 CI。
- **error\_log 自動化。** 用 `/schedule` 建一個每月任務：分析最近 50 個已合併 PR 的重複 bug，輸出建議新增的測試、ruff 規則或 REVIEW.md 條目到 `docs/testing/error_log/`。`gh pr` 在雲端無法使用，此任務要在本機跑。
- **Meta 層自我保護（最後做）。** 本 repo 根目錄 `.claude/settings.json` 的 deny 加入 `Edit(/.claude/hooks/**)`、`Edit(/.claude/settings.json)`、`Edit(/scripts/verify.py)`。這一步請你在 terminal 手動改，因為改完後 Claude 就不能再動這些檔案。
- **總覽文件。** 全部完成後更新「Claude-Starter 規則與機制總覽」：對比表中「完成前 verifier 回報」改為「硬擋（Stop hook）+ 驗證（CI）」，OS sandbox 改為「預設開啟」，並新增 autoMode、驗收測試、雲端、Projects 各一列。

## 在 terminal 執行

本機的 Claude Code 讀不到這份線上文件，先將它匯出成 Markdown 放進 repo，再讓 Claude 依檔案實作。

1. 在這份文件的匯出選單選 Markdown，存成 `docs/specs/2026-12-20-align-best-practices.md`。
2. 在 repo 根目錄執行 `git switch -c chore/align-best-practices`。
3. 啟動 `claude`，按 Shift+Tab 切到 Plan mode，貼上下面的 prompt。

```
請依 docs/specs/2026-12-20-align-best-practices.md 實作第 1 到 8 項與「小幅調整」，但跳過「Meta 層自我保護」，那項我自己改。

規則：
- 先列出每一項要改的檔案與新增的測試，等我確認再動手。
- 依文件順序做，一項一個 commit（英文 Conventional Commits），commit 前跑 uv run python scripts/verify.py verify。
- 新 hook 照現有慣例：Python 3.9+、無第三方依賴、經 run_hook.sh 啟動並在 settings 註冊；產生器的安全網要能檢查到它。
- 產生器新增的複製規則（stack 的 scripts/ 與 docs/）要保持 idempotent，並更新 golden fixture 與 test_cli。
- 規格與現有程式衝突時停下來問我，例如 /ship-pr 是否用到 git restore --staged、自訂 /verify 是否會被內建版蓋掉。
- 每項做完回報：改了哪些檔案、verify 輸出的最後 20 行、該項「驗收」步驟我要怎麼手動跑。
```

4. 全部完成後，自己手動完成 Meta 層自我保護，再用 `/ship-pr` 開 PR。
5. 合併後各機器執行 `uv tool upgrade claude-starter`，並重跑 `install_user.py install` 部署 autoMode 與沙箱設定。

## 最終驗收清單

用 `uv run claude-starter --target <暫存資料夾>` 產生一個新專案逐項測試。

- [ ] 故意讓測試失敗後，Claude 停下前被 Stop hook 送回，最多 3 輪
- [ ] 請 Claude 移除 Stop hook，被 deny 擋下
- [ ] 開一個測試失敗的 PR，`check` 失敗且無法合併
- [ ] 改動 `.claude/` 的 PR 需要 code owner 核准
- [ ] 寫入 `tests/acceptance/` 時跳出詢問
- [ ] `claude auto-mode critique` 沒有警告
- [ ] `gh api -X PUT repos/<o>/<r>/pulls/1/merge` 被擋
- [ ] macOS / Linux 上 `touch ../hello.txt` 失敗，`uv sync` 成功
- [ ] `claude --cloud` 小任務：setup script 成功、Stop hook 執行、PR 的 `check` 通過
- [ ] 總覽文件與 `security-model.md` 已更新

## 來源

- [Rethinking Claude Code best practices](https://claude.dev/blog/rethinking-claude-code-best-practices/)（Lydia Hallie，claude.dev Blog，2026-12-16）
- [Claude-Starter 規則與機制總覽](https://claude.ai/artifact/2nq2AGBPnGg8r7mQiGZQfr)
