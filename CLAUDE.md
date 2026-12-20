# CLAUDE.md（claude-starter repo 本身）

這個 repo 是**專案產生器**：`claude-starter` 指令把 `core/` + `stacks/<stack>/` 組合後複製到其他專案，`scripts/install_user.py` 把 `user/` 部署到 `~/.claude/` 與 Workspace。

## 模板不套用在本 repo
- `core/`、`stacks/`、`user/` 裡的 CLAUDE.md、settings、skills、agents、hooks 都是**要產生出去的模板**，裡面的規則（例如 Quality Gate 佔位、`/ship-pr`）不是本 repo 的工作規則
- 本 repo 自己的設定只有根目錄的 `CLAUDE.md`（本檔）與 `.claude/settings.json`
- 改模板時注意它會影響所有新專案；既有專案不會自動更新（見 README「升級既有專案」）

## 分層原則
- 規則的文字只放在一個擁有者，其他位置寫「見 X」：個人偏好在 `user/CLAUDE.md`，專案規則在 `core/CLAUDE.base.md`，流程細節在對應 skill
- settings 的 deny / ask 與 hook 屬於強制層，可以多層重複
- 複製到專案的 hook 一定要註冊；不註冊就不複製（選用 hook 用 `--with-*` 參數）
- `user/hooks/guard_secrets.py` 與 `core/.claude/hooks/protect_files.py` 的機密模式要一致（`tests/test_guard_consistency.py` 檢查）

## 驗證
- 唯一入口：`uv run python scripts/verify.py verify`（format-check、lint、validate-template、test，最後檢查 user/ 漂移）
- 單項：`uv run python scripts/verify.py test`、`lint`、`format-check`、`validate-template`
- commit 關卡：`.claude/hooks/pre_commit_gate.py` 在每次 `git commit`（包括內建 `/ship`）前檢查 staged 機密並跑完整 verify；被擋就修正後重試，不要繞過
- 本機試產生：`uv run claude-starter --target <暫存資料夾>`（讀 repo 內的模板，不用重新安裝）

## Golden fixture
- `tests/fixtures/claude_md_python_fastapi.golden.md` 是 `CLAUDE.base.md` + `python-fastapi/CLAUDE.stack.md` 的組合結果
- 只在**刻意**修改這兩個檔案或合併邏輯後重新產生：`uv run python tests/fixtures/regen_golden.py`
- 重新產生後用 `git diff tests/fixtures/` 確認差異都是預期的，並在回報中說明

## 自用的 PR review
- 根目錄的 `REVIEW.md` 與 `.github/workflows/claude-code-review.yml` 是本 repo 自己的 PR review 設定，與 `core/` 的版本不同是刻意的
- workflow 用 `REVIEW_SCRIPTS: core/.github/scripts` 直接執行模板內的腳本，等於每個 PR 都測一次模板版本

## 新增技術棧
1. `cp -r stacks/_template stacks/<new-stack>`
2. 填 `CLAUDE.stack.md`：與 base 同名的 `##` 段落（「環境與指令」「Quality Gate」「目錄」）會取代佔位，其他段落插入 `@@STACK@@`；不要用 base 已有的其他標題（例如「工作方式」），否則會整段取代
3. `settings.stack.json`（allow、deny、hooks）、`review-scope.txt`、`codeowners.txt`、`gitignore`、`scripts/check.sh`（Quality Gate 唯一入口，複製到專案根目錄）、`github/workflows/ci.yml`（複製到 `.github/`）
4. 選用：`hooks/`、`skills/`、`agents/`、`rules/`（路徑範圍規則，frontmatter 寫 `paths`），會複製到專案的 `.claude/` 下
5. 跑 verify；`tests/test_stack_rules.py` 會檢查 rules 的 frontmatter 與 stack agent 為唯讀

## 全域與 Workspace 設定
- `user/` 是唯一來源；不要直接改 `~/.claude/` 或 Workspace 的檔案
- `user/workspace/` 含個人資料夾結構，列在 `.gitignore`，不進 git；測試用 tmp 假資料
- 部署：`py -3 scripts/install_user.py diff [--workspace <路徑>]` 先看差異，再 `install`（寫入前備份到 `~/.claude/backup-<時間>/`）
- 寫入 repo 以外的位置前先向使用者確認目標路徑
