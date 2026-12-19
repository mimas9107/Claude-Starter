# 安全模型

AI 協作的安全控制分成多層，每層各有職責與限制。**任何一層都不是唯一防線**；Prompt 規則與 regex hook 尤其不能當成安全隔離。

## 控制層

| 層 | 職責 | 不應單獨依賴它完成 | 本模板對應 |
|---|---|---|---|
| Instructions / Rules | 行為指引、操作流程、何時要詢問；實作前先寫驗收測試並由使用者審閱（寫入 `tests/acceptance/` 由 permission ask 把關） | 強制安全限制（模型可能誤解或被注入的內容影響） | `CLAUDE.md`、skills |
| Tool Allowlist | 限定 agent 可用的工具 | OS 層級的檔案 / 網路隔離 | agents frontmatter 的 `tools` |
| Permission | 工具與操作的允許 / 詢問 / 拒絕；強制層檔案（hooks、settings、`scripts/check.sh`、CI 設定）禁止以檔案工具修改 | 完整防止間接命令（`bash -c`、script 內的操作、`sed -i` 改強制層檔案） | `.claude/settings.json` 的 `permissions` |
| Hook | 確定性檢查、阻擋、提示；Stop hook 在 `scripts/check.sh` 失敗時不讓 Claude 停下 | 完整解析所有 shell 語法；Stop hook 預設只在雲端 session 執行，連續失敗 3 次後放行 | `.claude/hooks/`，見 hooks README |
| Sandbox | OS 層級的檔案系統與網路隔離（僅 shell 命令，含其子程序） | 業務正確性與測試；檔案工具、MCP、hooks 不在 sandbox 內；原生 Windows 無 sandbox | 預設開啟（macOS / Linux，由 `install_user.py` 部署到使用者層），見 `sandbox-policy.md` |
| CI | 對每個 PR 執行 `scripts/check.sh`（`check`）；CODEOWNERS 要求強制層變更經人審核；是本機、雲端、Project thread 共同的最後防線 | 防止 agent 在本機的外部操作；需在 GitHub 設定 branch ruleset 才會擋合併 | `.github/workflows/ci.yml`、`.github/CODEOWNERS` |

## 預設政策

- Agent 在 repository 內完成工作；寫入 repository 以外的路徑需要使用者額外授權
- 不讀取、不使用 production secrets；需要設定值時詢問使用者或參考 `.env.example`
- 不連接 production database；本地測試 DB 使用專用帳號與可重建的資料
- Network 依任務需求開啟，預設最小化；安裝套件或執行外部下載的腳本需先詢問
- External mutation（push、PR、deployment、外部 API 寫入、DB 寫入）需明確確認；`/ship-pr` 的授權範圍見 `.claude/skills/ship-pr/SKILL.md`
- Deployment、production 操作不屬於一般開發授權
- Auto mode 的分類器規則（`autoMode`）只能放在使用者層 `~/.claude/settings.json`，由 claude-starter 的 `user/settings.json` 部署；專案層的 permission `ask` 規則在 auto mode 下仍會詢問

MCP server 擴大了 agent 可接觸的範圍，規範見 [MCP 安全規範](../integrations/mcp/security.md)。

細節：[permission-policy.md](permission-policy.md)、[sandbox-policy.md](sandbox-policy.md)、`.claude/hooks/README.md`。
