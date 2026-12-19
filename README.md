# claude-starter

Claude Code 協作開發的基礎模板。分成「通用核心（core）」與「技術棧（stacks）」兩層，
用 `claude-starter` 指令組合後複製到任何專案。

## 目錄結構

```text
claude-starter/
├── README.md
├── pyproject.toml                # 打包設定：註冊 claude-starter 指令，core/、stacks/ 打包為模板
├── init.py                       # 舊用法相容入口（不需安裝）
├── src/claude_starter/cli.py     # 指令本體：core + 指定 stack → 目標專案
├── core/                         # 通用，所有專案共用
│   ├── CLAUDE.base.md            # CLAUDE.md 骨架（stack 同名段落取代佔位，其餘插入 @@STACK@@）
│   ├── CLAUDE.local.md.example   # 個人專案規則範例（不進 git）
│   ├── REVIEW.md                 # PR review 規則（/review-changes 與 GitHub review 共用，含 review-scope）
│   ├── .gitignore                # 通用忽略規則（與目標專案既有 .gitignore 合併）
│   ├── .mcp.json                 # MCP 伺服器設定（預設空）
│   ├── .github/
│   │   ├── workflows/claude-code-review.yml  # PR 自動 review：plan → 分片 review → summary
│   │   └── scripts/
│   │       ├── review_plan.py            # 依 review-scope 決定要審的檔案、切分片、增量輪次
│   │       └── review_summary.py         # 彙整結果、留 inline comment、覆蓋率閘門
│   ├── .claude/
│   │   ├── settings.json         # 通用權限 + 安全 hooks
│   │   ├── settings.local.json.example  # 個人設定範例（選用 hooks 的註冊方式）
│   │   ├── hooks/
│   │   │   ├── run_hook.sh               # 跨平台 Python 啟動器（guard fail-closed / soft 放行）
│   │   │   ├── block_dangerous_bash.py   # 擋 rm -rf、push main、force push…
│   │   │   ├── protect_files.py          # 擋讀寫機密檔（模式與全域 guard_secrets.py 一致）、擋手改 lockfile
│   │   │   ├── session_start.py          # 選用：--with-session-start 才複製
│   │   │   └── notify.py                 # 選用：--with-notify 才複製（不支援 Windows）
│   │   ├── skills/
│   │   │   ├── plan-feature/SKILL.md     # /plan-feature 需求 → 可驗證 AC → checkpoints
│   │   │   ├── review-changes/SKILL.md   # /review-changes 交給 code-reviewer、verifier（必要時 security-reviewer）
│   │   │   ├── ship-pr/SKILL.md          # /ship-pr 檢查 → commit → push → PR（不用 /ship：與內建指令同名）
│   │   │   ├── progress/SKILL.md         # /progress 更新進度檔（跨 session 記憶）
│   │   │   └── verify-app/SKILL.md       # /verify-app 實際啟動應用、走一次真實流程並貼出輸出（避開內建 /verify）
│   │   └── agents/
│   │       ├── architect.md              # 唯讀架構調查與方案比較（條件式）
│   │       ├── code-reviewer.md          # 唯讀審查
│   │       ├── researcher.md             # 唯讀搜尋，只回報結論
│   │       ├── security-reviewer.md      # 唯讀安全審查（高風險變更才啟動）
│   │       ├── test-writer.md            # 撰寫測試
│   │       └── verifier.md               # 唯讀執行 Quality Gate，回報 PASS/FAIL/BLOCKED/NOT RUN
│   └── docs/
│       ├── README.md                     # 文件放置規則與導覽
│       ├── progress.md                   # 進度（/progress 維護，40 行內）
│       ├── progress-archive.md           # 進度存檔（平常不讀）
│       ├── architecture/overview.md
│       ├── guides/ai-coding-guidelines.md  # AI 開發規範、文件同步對照、回報格式
│       ├── specs/_template.md
│       └── decisions/0000-template.md
├── stacks/
│   ├── _template/                # 新增技術棧時複製這個資料夾
│   │   ├── CLAUDE.stack.md
│   │   ├── settings.stack.json
│   │   ├── review-scope.txt      # 注入 REVIEW.md 的 review-scope
│   │   ├── codeowners.txt        # 接在 .github/CODEOWNERS 之後的技術棧專屬路徑
│   │   ├── gitignore             # 技術棧專屬忽略規則
│   │   ├── scripts/check.sh      # Quality Gate 唯一入口 → 專案根目錄 scripts/（佔位：回報 BLOCKED）
│   │   ├── github/workflows/ci.yml  # → .github/workflows/ci.yml，每個 PR 跑 check.sh
│   │   ├── docs/                 # → 專案 docs/（python-fastapi：guides/cloud-environment.md 雲端環境設定）
│   │   └── hooks/
│   └── python-fastapi/           # Python 3.12 + FastAPI + PostgreSQL
│       ├── CLAUDE.stack.md
│       ├── settings.stack.json
│       ├── review-scope.txt
│       ├── gitignore
│       ├── hooks/ruff_format.py
│       ├── rules/                # 路徑範圍規則 → .claude/rules/（api、database、testing）
│       └── agents/migration-reviewer.md  # 唯讀 Alembic migration 審查
├── user/                         # 全域層的唯一來源，用 scripts/install_user.py 部署
│   ├── CLAUDE.md                 # 個人全域偏好 → ~/.claude/CLAUDE.md
│   ├── settings.json             # 全域機密 deny、autoMode 規則 + guard hook（合併進 ~/.claude/settings.json）
│   ├── settings.sandbox.json     # OS 沙箱設定（只在 macOS / Linux 合併；--no-sandbox 略過）
│   ├── hooks/
│   │   ├── guard_secrets.py      # 全域機密保護（檔案工具與 Bash / PowerShell 指令），不依賴 sh
│   │   └── check_env.py          # SessionStart：找不到 sh、沙箱缺 bwrap / socat、SSH remote 時警告
│   └── workspace/                # Workspace 資料夾層（Work、Sandbox、Notes、Data），--workspace 時部署；不進 git，只留在本機
├── scripts/
│   ├── verify.py                 # Quality Gate 唯一入口
│   └── install_user.py           # user/ → ~/.claude/ 與 Workspace（diff / install）
├── CLAUDE.md、.claude/settings.json  # 本 repo 自身的規則（meta 層）
```

### 分層

| 層 | 位置 | 放什麼 |
|---|---|---|
| 全域 | `user/` → `~/.claude/` | 個人偏好（語言、溝通、工作習慣）、全域機密 deny 與 `guard_secrets.py` |
| Workspace 資料夾 | `user/workspace/` → `<Workspace>/…` | 資料夾性質的約束（Work 不外流、Sandbox 放寬、Notes 不改原文、Data 原始資料唯讀） |
| 專案共用 | `core/` | 專案核心規則、Git 規範、Quality Gate 格式、安全 hooks、skills、agents |
| 技術棧 | `stacks/<stack>/` | 環境指令、框架規則、路徑範圍 rules、stack agent、格式化 hook |
| 單一專案 | 產生後的 `CLAUDE.md` 佔位、`docs/`；`CLAUDE.local.md`、`.claude/settings.local.json`（不進 git） | 專案描述、架構、規格、本機差異 |

規則文字只放在一個擁有者，其他位置寫「見 X」；settings 的 deny / ask 與 hook 是強制層，可以多層重複。

## 快速開始

需求：[uv](https://docs.astral.sh/uv/)、Python 3.8+（指令與 hooks 都用 Python 撰寫，無第三方套件）；GitHub Actions 上的 review 腳本使用 Python 3.10。

### 安裝成指令（建議）

```bash
# 安裝一次（只寫入使用者目錄：uv 的 tools 資料夾與 ~/.local/bin，不影響系統 Python）
uv tool install git+https://github.com/shannonchj/Claude-Starter

# 在專案資料夾中執行
cd my-project
claude-starter                          # 預設技術棧 python-fastapi，已存在的檔案不會被覆蓋
claude-starter --stack <stack>          # 指定技術棧
claude-starter --list                   # 列出可用技術棧
claude-starter --force                  # 強制覆蓋既有檔案（.claude/settings.json 一律合併，不會覆蓋）
claude-starter --target ../other        # 套用到其他資料夾

# 模板更新後
uv tool upgrade claude-starter

# 移除
uv tool uninstall claude-starter
```

要固定版本時，在網址後加 tag 或分支：`git+https://github.com/shannonchj/Claude-Starter@v0.1.0`。

### 不安裝、一次性執行

```bash
cd my-project
uvx --from git+https://github.com/shannonchj/Claude-Starter claude-starter --stack python-fastapi
```

### 舊用法（clone 本 repo 後執行，不需 uv）

```bash
python3 init.py --list
python3 init.py ../my-project                # 預設技術棧
python3 init.py <stack> ../my-project [--force]
```

### 選用 hooks

`session_start.py`、`notify.py` 預設不複製。需要時加 `--with-session-start`、`--with-notify`：複製腳本並註冊到 `.claude/settings.local.json`（不進 git）。`notify.py` 不支援 Windows，Windows 請改用全域層的通知 hook。

### 全域設定與 Workspace

```bash
py -3 scripts/install_user.py diff                              # 比對 user/ 與 ~/.claude
py -3 scripts/install_user.py install                           # 逐一確認後寫入，先備份
py -3 scripts/install_user.py diff --workspace <Workspace 路徑>  # 一併比對 Workspace 資料夾層
```

用系統 Python 執行：hook 指令會寫入這個直譯器的絕對路徑（不經過 sh，Windows 原生可用）。`settings.json` 只合併 `permissions.deny`、`autoMode` 的四個清單（去重聯集，第一項固定為 `"$defaults"`）與 claude-starter 管理的 hooks，model、theme、statusLine、其他 hooks 保留。`autoMode` 只從使用者層讀取，部署後執行 `claude auto-mode critique` 檢查規則，`claude auto-mode defaults` 對照內建規則；自動化腳本用 `claude -p` 時加 `--permission-mode auto`。`verify.py` 會檢查已部署的檔案是否漂移。

**Windows 需求**：專案層的 hooks 透過 `sh` 啟動，需要 Git for Windows。

### 會做哪些事

1. 複製 `core/` 全部內容到目標專案
2. 組合 `CLAUDE.md`：`CLAUDE.stack.md` 中與 `CLAUDE.base.md` 同名的 `##` 段落（「環境與指令」「目錄」）取代 base 的佔位內容，其他段落（「技術棧規則」）插入 `@@STACK@@` 位置
3. 組合 `REVIEW.md`：用 `stacks/<stack>/review-scope.txt` 取代 `review-scope` 區塊（沒有就用 core 的通用預設）
4. 合併 `core/.claude/settings.json` 與 `stacks/<stack>/settings.stack.json`（權限清單去重、hooks 依事件合併），再合併進既有 `.claude/settings.json`（保留既有設定，舊格式的 hook 指令會被替換；既有檔案不是合法 JSON 時不寫入任何檔案並以 exit 1 結束）
5. 複製 stack 的 `hooks/`、`skills/`、`agents/`、`rules/`（若有）到 `.claude/`，`scripts/` 到專案根目錄（`*.sh` 設為可執行）、`github/` 到 `.github/`、`docs/` 到 `docs/`；`.github/CODEOWNERS` 由 core 版本接上 stack 的 `codeowners.txt`；`notify.py`、`session_start.py` 只在指定 `--with-*` 時複製
6. 合併 `core/.gitignore` 與 `stacks/<stack>/gitignore`，只追加目標專案缺少的規則
7. hooks 指令一律透過 `.claude/hooks/run_hook.sh` 啟動，由它在執行時尋找 Python 3，產生的 `settings.json` 與平台無關（見 `core/.claude/hooks/README.md`「啟動器」）

## 初始化後的檢查清單

- [ ] 編輯 `CLAUDE.md`：替換所有 `<...>` 佔位內容，刪掉不適用的規則
- [ ] 在專案中啟動 Claude Code，執行 `/init` 讓它依實際程式碼補充或修正 CLAUDE.md（記得再人工審核）
- [ ] 填寫 `docs/architecture/overview.md`；新增其他文件時依 `docs/README.md` 的放置規則，並更新 `CLAUDE.md`「需要時再讀的文件」表格
- [ ] 調整 `docs/guides/ai-coding-guidelines.md` §2 專案特有禁止事項、§6 文件同步對照
- [ ] 調整 `REVIEW.md`：品質順序、專案特有的 Important 條件、不審查的目錄、`review-scope` 層級
- [ ] 使用 GitHub PR review（完整步驟與排錯見 `docs/guides/ai-coding-guidelines.md`「PR 自動 review」）：
  - 安裝 Claude GitHub App 並在 repo secrets 設定 `CLAUDE_CODE_OAUTH_TOKEN`：執行 `/install-github-app`（不要選它提議的 review workflow），或手動安裝 https://github.com/apps/claude 再用 `claude setup-token` 產生 token；只設 secret 沒裝 App 會出現 401
  - `REVIEW.md` 要合併進 main 後才生效（規則讀 base 分支）
  - 每個 PR 自動跑最多 3 輪；要再跑一輪時移除後重新加上 `claude-review` label
  - 要擋合併：依 `docs/guides/ai-coding-guidelines.md`「CI 與分支規則」設定 branch ruleset，required checks 為 `check`（`ci.yml`）與 `summary`（有檔案沒審完時會失敗）
- [ ] 把 `.github/CODEOWNERS` 的 `@<owner>` 換成實際帳號，並在 ruleset 勾選 Require review from Code Owners
  - 改了 workflow 的 PR 本身不會被 review，改 workflow 要單獨開 PR
- [ ] 視需要在 `.mcp.json` 加入 MCP 伺服器（GitHub、PostgreSQL…）
- [ ] 第一次使用時執行 `/hooks` 確認 hooks 已載入
- [ ] 執行 `py -3 scripts/install_user.py install` 部署全域設定（只需做一次；user/ 更新後再執行）

## 日常流程

| 階段 | 做法 |
|---|---|
| 規劃 | `/plan-feature <需求描述>` → 產出 `docs/specs/<slug>.md` → 你確認 |
| 驗收測試 | `/plan-feature` 把自動驗證的 AC 寫成 `tests/acceptance/<slug>/` → 你審閱後獨立 commit；之後寫入該資料夾一律詢問 |
| 實作 | 依 checkpoint 逐步實作，每個 checkpoint 跑完驗證、符合預期結果才進下一步；大改動先開 Plan mode（Shift+Tab） |
| 測試 | 請 test-writer agent 補測試，或在計畫中採 TDD |
| 驗證 | verifier agent 執行 `scripts/check.sh`，PASS 才算完成；`/verify-app` 實際啟動應用並執行手動驗收條件 |
| 雲端 / Projects | 依 `docs/guides/cloud-environment.md` 設定雲端環境；Project 用 `docs/agents/project-instructions.md` 的指示與派工範本 |
| 審查 | `/review-changes` |
| 交付 | `/ship-pr` |
| 記錄 | 任務告一段落時 `/progress`；新 session 開頭請 Claude 讀 `docs/progress.md` |

## 新增技術棧

1. `cp -r stacks/_template stacks/<new-stack>`
2. 填寫 `CLAUDE.stack.md` 的「環境與指令」「目錄」「技術棧規則」（標題要與 base 一致才會取代佔位）
3. 在 `settings.stack.json` 加入該技術棧的 `permissions.allow` 與 hooks
4. 在 `gitignore` 列出該技術棧的產物與快取；在 `review-scope.txt` 設定核心程式目錄與 lockfile；在 `codeowners.txt` 列出影響檢查或依賴的設定檔
5. 填寫 `scripts/check.sh`（Quality Gate 唯一入口，Stop hook、verifier、CI 共用）與 `github/workflows/ci.yml` 的環境設定步驟
6. 在 `hooks/` 放格式化等腳本（參考 `python-fastapi/hooks/ruff_format.py`）
7. 需要時加入 `skills/`、`agents/`、`rules/`（路徑範圍規則，frontmatter 寫 `paths`）子資料夾，`claude-starter` 會自動複製到 `.claude/` 下
8. 本機測試：`python3 init.py <new-stack> <暫存資料夾>`（直接讀 repo 內的模板，不用重新安裝）
9. 合併進 main 後，各台電腦執行 `uv tool upgrade claude-starter` 取得新模板；要發布固定版本時，更新 `src/claude_starter/__init__.py` 的 `__version__` 並打 git tag

## 升級既有專案

重新執行 `claude-starter` 會把新的權限與 hook 註冊合併進既有的 `.claude/settings.json`；其他已存在的檔案仍不會被覆蓋，需要時加 `--force`（`--force` 也不會覆蓋 `settings.json`，一樣是合併）。

`CLAUDE.md` 等其他檔案的模板更新不會自動進入既有專案，需要時手動合併，例如：

- CLAUDE.md 新增的 `## Quality Gate` 段落（檢查指令的唯一來源，`/review-changes`、`/ship-pr`、verifier 都依賴它）
- python-fastapi 的 Quality Gate ruff 指令改為只檢查 `app tests`（不要用 `.`：會依專案設定檢查並改寫 `.claude/hooks`）
- skill 改名：`.claude/skills/ship/` → `ship-pr/`、`review/` → `review-changes/`（同步修改 SKILL.md 的 `name:` 與 CLAUDE.md 中的指令名稱）；舊名稱與 Claude Code 內建的 `/ship`、`/review` 衝突，自訂版本不會載入
- `block_dangerous_bash.py` 新增「在 main / master 上 commit 就阻擋」：把 `core/.claude/hooks/block_dangerous_bash.py` 複製到專案的 `.claude/hooks/`（已註冊，不用改 settings）
- 新增的 `.claude/agents/verifier.md`、`.claude/hooks/README.md`、`docs/security/`：在空資料夾套用一次後複製過去

## 開發 Starter 本身

```bash
uv sync --group dev                              # 安裝 pytest、ruff（dev group，不影響 runtime 依賴）
uv run python scripts/verify.py verify           # 完整 Quality Gate（CI 執行的就是這個）
uv run python scripts/verify.py test             # 全部 pytest
uv run python scripts/verify.py lint             # ruff check（只檢查）
uv run python scripts/verify.py format-check     # ruff format --check（只檢查）
uv run python scripts/verify.py validate-template  # 模板結構、skill / agent contract
```

- 修正 lint / 格式：`uv run ruff check --fix . && uv run ruff format .`（會修改檔案，不在 verify 中執行）
- 只跑 hooks 並列出已知限制（xfail）：`uv run pytest tests/hooks -rx`
- PR 自動 review：本 repo 用 core 的 review 流程審自己的 PR。`.github/workflows/claude-code-review.yml` 是 `core/.github/workflows/claude-code-review.yml` 的副本（只有 `REVIEW_SCRIPTS` 指向 `core/.github/scripts`），改 workflow 時先改 core 版本再同步，`tests/ci/test_review_workflow.py` 會檢查；審查規則在根目錄 `REVIEW.md`（不是模板 `core/REVIEW.md`）。需要安裝 Claude GitHub App 並設定 repo secret `CLAUDE_CODE_OAUTH_TOKEN`（見 `core/docs/guides/ai-coding-guidelines.md`「PR 自動 review」）

- 測試只在 tmp 目錄產生檔案；`tests/conftest.py` 會在 session 結束時比對 `core/`、`stacks/`、`src/` 等檔案的 SHA-256，測試改到 repo 就失敗
- 刻意修改 `core/CLAUDE.base.md` 或 `stacks/python-fastapi/CLAUDE.stack.md` 後，執行 `uv run python tests/fixtures/regen_golden.py` 更新 golden 檔，並檢查 diff
- CI：`.github/workflows/ci.yml`（ubuntu + windows × Python 3.9 / 3.13，執行 `verify`）；`core/.github/` 是給使用者專案的模板，不會在本 repo 執行
- 規格與計畫：`docs/specs/`；待手動驗證項目：`docs/testing/manual-verification.md`
- 修改 `core/.claude/skills/` 或其依賴的 agent / 規則後，依 `docs/testing/skill-evals/` 的 scenario 重跑回歸評估（人工，每個 scenario 至少 2 次），結果寫進 `results/`

## 節省 token 的原則（維護模板時請遵守）

- CLAUDE.md 控制在 100 行內，只寫 Claude 從程式碼看不出來的事；細節放 `docs/`，CLAUDE.md 只留「需要時再讀」的指標
- `@path` 引用會在**每次** session 載入；只有每次都需要的檔案才用 `@`，其餘寫成「需要時讀 docs/xxx.md」
- 流程性的說明放 skills（呼叫時才載入），不要塞進 CLAUDE.md
- linter / formatter 會處理的事不要寫成規則，交給 hooks
- 用 `/context` 檢查 memory files 佔比，超過 5–10% 就拆分
