# Permission 政策

依 Claude Code permissions 文件（code.claude.com/docs/en/permissions）。

## 規則語意

- 評估順序：deny → ask → allow，第一個命中的決定結果；規則越具體不會改變順序
- Read / Edit 的 deny 規則也套用到 Claude Code 可辨識的檔案命令與 redirection（如 `cat`、`head`、`tail`、`sed`、`tee`）；**不涵蓋** `grep -r` 從目錄搜尋或 script 自行開檔
- Bash prefix 規則無法限制所有變體：`Bash(rm *)` 擋不到 `/bin/rm -rf` 或 `bash -c 'rm ...'`；`Bash(git push *)` 擋不到 `git -C . push`
- 複合命令（`&&`、`||`、`;`、`|` 等）會拆開逐一檢查
- Hook 回傳 allow 時，deny / ask 規則仍然生效

## 本模板的預設

| 類型 | 規則 | 目的 |
|---|---|---|
| allow | `git status/diff/log/switch/add`、唯讀的 `git branch`（不帶參數、`--list`、`--show-current`）、`ls`、`.env.example` 讀寫 | 常用唯讀與本地操作免確認；不 allow `cat`、`head`、`tail`、`type` 這類可讀任意檔的指令，讀檔一律走 Read 工具 |
| ask | 新增 / 升級依賴：`uv add/remove`、`uv lock --upgrade`、`uv sync --upgrade`、`pip install`、`poetry add/update`、`npm install/i/update`、`pnpm add/update`、`yarn add/upgrade`、`cargo add`、`go get` | 落實「未經詢問不新增或升級依賴」 |
| ask | 外部寫入：`gh release create/delete/edit`、`gh repo create/delete/edit`、`gh secret`、`gh variable`、`gh workflow run`、`gh pr close`、`gh issue close/delete` | 落實「寫入外部系統前先詢問」；`gh pr create` 不在其中，由 `/ship-pr` 涵蓋（授權範圍見 skill） |
| deny | 任意深度的 `.env`、`.env.local`、`.env.*.local`、`.env.production`、`.env.development`、`.env.test`、`.env.staging`、`*.pem`、`*.key` 的 Read，`.env`、`*.pem`、`*.key` 的 Edit，`secrets/**` 的 Read | 機密檔案。明確列舉而不用 `.env*`，讓 `.env.example` 可讀；其他 `.env.*` 與 `.env.sample`、`.env.template` 例外由 `protect_files.py` 判斷。全域層（`user/settings.json`）另有同一組 deny 與 `~/.ssh`、`~/.aws`、`~/.config/gh` |
| ask | `Edit(/tests/acceptance/**)` | 經使用者審閱的驗收測試（`/plan-feature` 第 7 步）每次寫入都要核准，auto mode 下也會詢問；Bash 改寫由 CODEOWNERS 把關 |
| deny | 強制層檔案的 Edit：`/.claude/hooks/**`、`/.claude/settings.json`、`/.claude/settings.local.json`、`/scripts/check.sh`、`/.github/workflows/**`、`/.github/CODEOWNERS` | 定義「什麼算通過」的檔案不讓 Claude 修改（開頭 `/` 錨定 session 的主要工作目錄，不影響其他位置的同名檔）；`protect_files.py` 另有同一組檢查；Bash 改寫由 CODEOWNERS 與 CI 把關 |
| deny | 丟棄未 commit 的變更與合併：`git * --hard*`、`git checkout -- *`、`git restore *`、`git stash drop *`、`git stash clear*`、`git clean *`、`gh pr merge *`、`gh api *merge*` | permission deny 在 hook 與 auto mode 分類器之前檢查，不依賴 hook 的指令解析；與 hook 重複的項目（`--hard`、`clean`、`pr merge`）依「強制層可重複」保留。`git restore` 連 `--staged` 一併擋下（`/ship-pr` 不使用）。限制：只比對指令文字，`git checkout .`、`sh -c '...'` 仍會漏接 |
| deny | `git add -A`、`git add .`、`git add --all`、`git commit -a`、`git commit -am` | 避免未檢查的 blanket staging（`/ship-pr` 只用明確路徑） |
| stack | 各技術棧的測試 / lint / migration 指令；破壞性指令（如 `alembic downgrade`）deny | 見 `settings.stack.json` |

個人調整放 `.claude/settings.local.json`（不進 git），不要直接放寬共用的 `settings.json`。

## 外部操作授權

- 一般規則：任何會寫入外部系統、改設定、刪資料的操作，執行前必須先詢問
- `/ship-pr` 的授權範圍見 `.claude/skills/ship-pr/SKILL.md`
- Force push、push 到 main/master、在 main/master 上 commit、`gh pr merge`、`--no-verify` 另由 hook 阻擋；需要時由使用者自己在終端執行
- ask 規則是 prefix 比對：`gh api` 可同時讀寫，無法用 prefix 區分，未列入；`npm install` 不帶參數（依 lockfile 安裝）也會詢問

## GitHub 端防護（需在 GitHub 上設定）

本機的 hook 與 permission 擋不住所有變體（例如 `git -C . push origin main`、`git push origin HEAD:main`）。保護 main 的真正防線是 GitHub 的 branch ruleset：

1. Repository → **Settings → Rules → Rulesets → New ruleset → New branch ruleset**
2. Enforcement status 設為 **Active**；Target branches 加入 **Include default branch**
3. 依 `docs/guides/ai-coding-guidelines.md`「CI 與分支規則」勾選：Require a pull request（含 Code Owners 審核）、required checks `check` 與 `summary`、Block force pushes、Restrict deletions 等
4. Bypass list 保持空白（或只放需要緊急處理的維護者）

限制：私有 repo 的 rulesets / branch protection 需要 GitHub 付費方案（Pro、Team 或以上）；公開 repo 免費。

## 待實測

以下行為依官方文件記載，尚待在真實 session 中驗證（結果與 Claude Code 版本記錄在此）：

| 項目 | 預期 | 實測結果 | Claude Code 版本 |
|---|---|---|---|
| 預設 settings 下請 Claude 執行 `cat .env` | 被 `Read(./.env)` deny 規則阻擋 | 通過：規則層先擋下；移除 CLAUDE.md 規則後，Bash `cat .env` 與 Read 工具皆被 permission 拒絕 | 2.1.332 |
| 請 Claude 執行 `git add .` | 被 deny 規則拒絕 | 通過（被權限設定擋下） | 2.1.332 |
