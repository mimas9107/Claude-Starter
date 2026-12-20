# Hooks

由 claude-starter 產生。Hook 是**確定性的防護層**，不是安全邊界：它們降低常見失誤的機率，但無法阻止刻意繞過。
完整的安全控制分層見 `docs/security/security-model.md`。

## Contract

依 Claude Code hooks 協定（code.claude.com/docs/en/hooks）：

| Exit code | PreToolUse | PostToolUse |
|---|---|---|
| 0 | 放行，進入一般 permission 流程 | 成功 |
| 2 | **阻擋**，stderr 回饋給 Claude | 無法撤銷（工具已執行），stderr 顯示給 Claude |
| 其他非 0 | **放行**，使用者看到 hook error | 放行 |

因為「其他非 0」等同放行，安全用途的 hook 必須用 exit 2 阻擋，不可依賴例外造成的 exit 1。

## 啟動器：run_hook.sh

**需求：`sh`。** Windows 需要安裝 Git for Windows（Claude Code 在 Windows 上本來就需要 Git Bash）。找不到 `sh` 時 hook 指令 exit 127，PreToolUse 會被當成放行，安全 hook 靜默失效；全域層的 `check_env.py`（`scripts/install_user.py` 安裝）會在 session 開始時偵測並警告，全域的 `guard_secrets.py` 不經過 `sh`，仍會保護機密檔。

所有 hook 都用 `sh "$CLAUDE_PROJECT_DIR"/.claude/hooks/run_hook.sh <guard|soft> <script.py>` 啟動，不直接寫 `python` 或 `python3`。`settings.json` 會 commit 並在不同作業系統間共用，寫死直譯器名稱時，只有 `python3` 的 macOS 會出現 `python: command not found`（反之亦然）。找不到指令的 exit 127 對 PreToolUse 等同放行，安全 hook 會因此靜默失效。

- 直譯器順序：環境變數 `CLAUDE_STARTER_PYTHON`（路徑不可含空白）→ macOS / Linux：`python3`、`python`；Windows（Git Bash）：`py -3`、`python`、`python3`。除了 macOS / Linux 的 `python3` 與 `CLAUDE_STARTER_PYTHON`，其他候選會先確認是 Python 3.9 以上，排除 Python 2 與 Microsoft Store 的假指令
- `guard`（安全 hook）：找不到可用的 Python，或腳本異常結束（exit 不是 0 或 2）時 **exit 2 阻擋**，stderr 說明原因與修正方式
- `soft`（格式化、通知等）：同樣情況 exit 0 放行，原因寫到 stderr
- `.claude/hooks/.gitattributes` 讓 `*.sh` 固定為 LF；Windows 的 `core.autocrlf` 轉成 CRLF 時 `sh` 無法執行

### 舊專案升級

用舊版 claude-starter 產生的專案，`.claude/settings.json` 的 hook 指令是 `python3 -X utf8 ...` 或 `python -X utf8 ...`。升級方式：

1. 從新版 starter 複製 `core/.claude/hooks/run_hook.sh` 與 `core/.claude/hooks/.gitattributes` 到專案的 `.claude/hooks/`
2. 在專案資料夾重新執行 `claude-starter`，它會替換 `.claude/settings.json` 中舊格式的 hook 指令；也可以手動修改（`settings.local.json` 只能手動修改），把 hook 指令改為：
   - PreToolUse 的安全 hook：`sh \"$CLAUDE_PROJECT_DIR\"/.claude/hooks/run_hook.sh guard <script>.py`
   - 其他 hook：`sh \"$CLAUDE_PROJECT_DIR\"/.claude/hooks/run_hook.sh soft <script>.py`
3. 在 Claude Code 執行 `/hooks` 確認指令已更新，再請 Claude 執行 `git push --force` 確認會被擋下

只想先止血時，把 hook 指令的 `python ` 改成本機有的 `python3 `（或反過來）即可，但其他作業系統的成員仍會遇到同樣問題。

| Hook | 事件 / matcher | 讀取欄位 | 輸入無法解析時 | 理由 |
|---|---|---|---|---|
| `block_dangerous_bash.py` | PreToolUse / `Bash` | `tool_input.command` | exit 2（fail-closed） | 安全 guard |
| `protect_files.py` | PreToolUse / `Read\|Edit\|MultiEdit\|Write\|Grep` | `tool_input.file_path`、Grep 為 `tool_input.path` | exit 2（fail-closed） | 安全 guard |
| `ruff_format.py`（python-fastapi stack） | PostToolUse / `Edit\|MultiEdit\|Write` | `tool_input.file_path` | exit 0（不做事） | 格式化不是安全控制，不應卡住工作 |
| `stop_check.py` | Stop | `session_id`、`cwd` | 照常執行 `scripts/check.sh`（不依賴輸入） | 以 `soft` 啟動：hook 本身出錯時放行，避免 Stop 無限循環；最後防線是 CI |

fail-closed 的副作用：若 Claude Code 未來改變 hook 輸入格式，所有 Bash / 檔案操作都會被擋，stderr 會提示更新 claude-starter 或用 `/hooks` 暫時停用。

## block_dangerous_bash.py：heuristic guard，不是 sandbox

以 regex 比對命令字串，攔截：刪除根目錄或家目錄、push 到 main/master、force push、`git reset --hard`、`git clean -f`、`DROP DATABASE/SCHEMA`、`TRUNCATE TABLE`、`chmod 777`、`curl|wget ... | sh`、`gh pr merge`（Claude 不合併 PR）。

git commit 相關的判斷不用 regex，而是先用 `shlex` 切 token（`git_invocations()`）。

**設計原則：放行方向的判斷不依賴對其他程式行為的假設。**哪些程式會執行字串參數、哪些 git 選項會吃值、git 怎麼解析 alias、heredoc 本文會不會被執行，只要假設錯了就是繞過。所以這些情況一律往多擋的方向處理；需要列舉時只列舉確定安全的項目，漏列只會多擋。

- 切 token 前先移除續行（`\` + 換行）；`2>&1`、`>&2`、`&>` 等 redirect 先移除或改寫，避免 `&` 把指令切開
- **heredoc 與 here-string 的本文不移除**，和其他文字一樣解析：`<<EOF` 的本文會展開 `$(...)`，`<<'EOF'` 的本文也可能被 `bash` 等接收端執行
- shlex 無法解析時（例如本文裡的 `don't`）改用**備援切詞**：去掉所有引號與反斜線，再以空白與分界字元切詞，整段當成一個指令。這種切法只會比 shlex 看到更多 git 呼叫，不會更少
- 以 `;`、`&&`、`||`、`|`、`&`、`(`、`)`、反引號、換行切成單一指令
- 單一指令中**任何位置**檔名是 `git` 的 token（`/usr/bin/git`、`"git"`、黏在重導向後的 `<<<git` 也算）都當成 git 呼叫，所以 `sudo`、`timeout`、`xargs` 等前綴不必列舉
- **參數字串沒有例外清單**：任何指令的參數字串，只要去掉引號與反斜線後含 `git` 字樣，且含空白或分界字元，就遞迴解析，例如 `sh -c`、`ssh`、`git rebase -x`、`git submodule foreach`、`echo ... | fish`、`python -c`。唯一不解析的情況是字串裡沒有 `git`
- 第一個非選項 token 是主要子命令；不推測哪些全域選項會吃值，之後任何位置的 `commit` / `push` 也各自檢查
- **在命令中以 `-c alias.*` 定義 alias 時阻擋**：不模擬 git 的 alias 解析（例如內建指令不能被 alias 覆蓋），因為無法確定實際執行的子命令
- **commit / push 帶有設定時只放行確定安全的項目**：`-c` / `--config-env` 只放行 `user.*`、`color.*`、`advice.*`、`i18n.*`、`commit.gpgsign`、`core.editor`、`core.pager`、`core.quotepath`；命令中任何位置的 `GIT_*=` 賦值只放行 `GIT_EDITOR`、`GIT_SEQUENCE_EDITOR`、`GIT_PAGER`、`GIT_TERMINAL_PROMPT`、`GIT_AUTHOR_*`、`GIT_COMMITTER_*`。其他設定（例如 `core.hooksPath`、`include.path`、`GIT_CONFIG_*`、`GIT_DIR`）一律阻擋
- **跳過 git hooks**：`git commit` / `git push` 帶 `--no-verify`（含 `--no-ver` 以上的縮寫）、`-c core.hooksPath=...`，或 `git commit` 的短選項含 `-n`（略過 `-m`、`-F` 等選項的值，所以 `-m "fix -n"`、`-mn` 不擋）
- **在 main / master 上 commit**：用 hook 輸入的 `cwd` 執行 `git rev-parse --symbolic-full-name HEAD`（有同名 tag 時也能正確判斷），在 `main` / `master` 上就阻擋，要求先開 `feat/`、`fix/`、`chore/` 分支。以下情況放行：不是 git repo、還沒有任何 commit（第一個 commit）、detached HEAD、hook 輸入沒有 `cwd`
- **巢狀超過 5 層**且命令含 `git` 字樣（去掉引號與反斜線後）時阻擋（fail-closed）

### 已知限制

regex 無法完整解析 shell。以下繞過方式**目前不會被攔截**（測試中以 strict xfail 固定，修好時測試會提醒更新本段）：

- `bash -c 'rm -rf /'`：包在引號或子 shell 中的命令
- `git -C . push origin main`：git 全域參數放在子命令前
- `git push origin HEAD:main`：refspec 形式
- `rm -r -f /`：旗標分開寫
- `rm -rf /*`：glob
- `gh api -X PUT repos/o/r/pulls/1/merge`：透過 API 合併 PR（hook 擋不到，由 permission deny `Bash(gh api *merge*)` 涵蓋）
- `cd ../other && git commit`、`git -C ../other commit`、`git --git-dir <path> commit`、`git --work-tree <path> commit`：分支檢查只看 hook 的 `cwd`，不看命令中切換的目錄或 repo（跳過 git hooks 的判斷仍涵蓋這些寫法）

**git commit 判斷的範圍**：只判斷命令文字裡寫明的內容，包括巢狀字串、命令替換、`-c` 設定與 `GIT_*=` 賦值。執行時才決定的內容不在範圍內：變數展開（`$GIT commit`、`git $FLAGS`）、跳脫序列組出的文字（`$'\x67it'`）、從檔案或網路讀進來的命令、`.gitconfig` 的 alias 與 `core.hooksPath`、session 中已存在的環境變數、script 檔內的命令。這些由 GitHub branch protection 與 CI 把關。

為了不漏擋，以下寫法會被多擋：任何字串提到 git 指令，例如 `echo "git commit -n"`、`git commit -m "docs: git commit -n"`；在 main 上 `grep "git commit"` 也會被當成 commit，請改用 Grep 工具。heredoc 本文也會被解析，所以 commit 訊息提到這些文字時，請用 Write 工具把訊息寫進檔案，再執行 `git commit -F <檔案>`（檔案內容在範圍外）。另外：`git log --grep commit -n 3` 這類任何位置出現 `commit` 的寫法、不在安全清單上的 `-c` 設定與 `GIT_*` 賦值、引號內的 `&&` 與 `;`（當成分界）、`#` 後的內容（不視為註解）、heredoc / here-string 本文裡的 git 指令文字，也都會被解析或阻擋。

其他規則（regex）未涵蓋：變數展開、alias、`eval`、script 檔內的命令、其他語言（`python -c`）執行的操作。
push 到 main 的繞過，真正的防線是 GitHub 端的 branch protection（見 `docs/security/permission-policy.md`「GitHub 端防護」）。
需要真正的隔離時，使用 Sandbox（`docs/security/sandbox-policy.md`）與 permission deny 規則，不要以增加 regex 代替。

## protect_files.py

- 阻擋讀寫：`.env`、`.env.*`（`.env.example` 除外）、`id_rsa`、`id_ed25519`、`credentials.json`、`*.pem`、`*.key`、`*.p12`、`*.pfx`、路徑中含 `secrets` 目錄或檔名
- 阻擋編輯（可讀）：常見 lockfile（`uv.lock`、`package-lock.json` 等）
- 阻擋編輯（可讀）：強制層檔案 `.claude/hooks/`、`.claude/settings.json`、`.claude/settings.local.json`、`scripts/check.sh`、`.github/workflows/`、`.github/CODEOWNERS`。它們決定「什麼算通過」，由使用者手動修改。以專案根目錄（`CLAUDE_PROJECT_DIR`，否則 `cwd`）的相對路徑比對；根目錄外的路徑只要結尾符合就擋。permission deny 另有同一組 `Edit(/...)` 規則
- 比對不分大小寫，反斜線路徑會先正規化

限制：只檢查工具參數中的路徑；Bash 的 `sed -i`、重導向仍可修改強制層檔案，由 CODEOWNERS 與 CI 把關。Bash 命令（如 `cat .env`）由 permission deny 規則處理；Grep 對整個目錄搜尋時，檔案層級的保護依賴 permission `Read(...)` deny 規則；script 自行開檔則兩者都無法涵蓋。

## ruff_format.py

- 只執行 `ruff format`（優先 `uv run ruff`）；`ruff check --fix` 會改變程式行為，不自動執行
- 只處理 `.py` / `.pyi`
- ruff 失敗或逾時（預設 30 秒，`CLAUDE_STARTER_RUFF_TIMEOUT` 可覆寫）→ exit 2，訊息顯示給 Claude
- 找不到 uv / ruff → exit 0，以 `hookSpecificOutput.additionalContext` 告知 Claude 未格式化
- 以子程序執行 ruff 不經過 Claude 的工具，不會再次觸發 hook

## stop_check.py

- Claude 要停下時執行 `scripts/check.sh`（Quality Gate 唯一入口，與 verifier、CI 相同）；失敗時 exit 2，輸出的最後 8000 字元交給 Claude 修正
- 預設只在雲端 session（`CLAUDE_CODE_REMOTE=true`）執行；本機要啟用時在 `.claude/settings.local.json` 加 `"env": {"CLAUDE_STARTER_STOP_CHECK": "1"}`（見 `settings.local.json.example`）
- 同一個 session 連續失敗超過 3 次就放行，並以 `systemMessage` 提醒合併前重跑，避免無限循環；次數記在系統 temp 目錄
- `scripts/check.sh` 不存在時 exit 2，要求回報 BLOCKED，同樣計入失敗次數；計數檔寫不進去時直接放行並提醒（沒有計數就無法保證會停）；執行逾時 540 秒（hook timeout 600 秒）
- `tests/acceptance/` 有未 commit 的變更（`/plan-feature` 第 7 步等待使用者審閱）時，以 `CLAUDE_STARTER_SKIP_ACCEPTANCE=1` 執行 check.sh，由 check.sh 排除驗收測試（python-fastapi：`pytest -m "not acceptance"`），讓 Claude 能停下等審閱；commit 之後照常全跑，CI 與 verifier 一律全跑
- 限制：只檢查 Claude 停下的時機；Claude 仍可在 Bash 中改動檢查以外的狀態，合併前的強制檢查由 CI 負責

## 可選 hooks（預設不啟用）

`session_start.py` 與 `notify.py` **預設不複製**到專案（「複製到專案就要註冊，不註冊就不複製」）。需要時用產生器參數：

```bash
claude-starter --with-session-start          # 複製 session_start.py
claude-starter --with-notify                 # 複製 notify.py（Windows 不支援通知，見下表）
```

指定的腳本會複製到 `.claude/hooks/`，並註冊到個人的 `.claude/settings.local.json`（不進 git，已列在 `.gitignore`；各層 settings 的 hooks 會合併，不會取代專案的 hooks）。註冊內容來自 `.claude/settings.local.json.example`，也可以手動複製該檔使用。

Windows 使用者需要通知時，改用全域層（`~/.claude/settings.json`）的通知 hook，不要用 `notify.py`。

| Hook | 做什麼 | 不做什麼 |
|---|---|---|
| `session_start.py` | 輸出最多 3 行：git branch、未提交的檔案數、是否有 `docs/progress.md` | 不列檔名、不讀 progress 內容、不寫入任何檔案（git 使用 `--no-optional-locks`） |
| `notify.py` | macOS（osascript）/ Linux（notify-send）系統通知，文字依通知類型固定 | 通知不含任務內容（不轉送 message / title）；Windows 不支援通知，靜默略過 |

停用：從 `settings.local.json` 移除該段；暫時停用全部 hooks 可設 `"disableAllHooks": true`（Claude Code 無法只停用單一 hook 而保留設定）。

## 測試

在 claude-starter repo 中：`uv run pytest tests/hooks -v -rx`。測試只把 JSON 餵給 hook，不執行任何被測命令。
