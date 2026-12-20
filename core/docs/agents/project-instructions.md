# 雲端版委派：Project instructions 與派工範本

把工作交給雲端 session 或 Project thread 時使用。這些執行位置不一定套用本機的全域設定與專案的 `.claude/` 設定（對照表見技術棧提供的 `docs/guides/cloud-environment.md`），所以完成標準與禁區必須寫在指示裡；真正擋得住的是 CI（`check`）、CODEOWNERS 與 branch ruleset。主對話內委派 subagent 時仍用 [agent-task-contract.md](agent-task-contract.md)。

## Project instructions

建立 Project 時貼進 General，替換 `[...]`：

```
This project is for [範圍] in [repo].

You're done when `sh scripts/check.sh` passes and you've followed .claude/skills/verify-app/SKILL.md. Include both outputs when you report back.

tests/acceptance/, scripts/check.sh, .claude/ and .github/ are off limits, because they decide what passes. If one looks wrong, or you can't reach something you need, stop and say what's blocking you instead of working around it.

Ask me before anything that leaves the repo, like a deploy, a release or a message. Open a PR when you're done; never merge.
```

## 派工範本

```
Here's what needs to happen:
1. [任務與原因]. It's done when [對應的驗收測試].
2. [任務與原因]. It's done when [檢查]. It needs the first one, so wait until that's merged.
Propose the threads and wait for my go-ahead. Run three at a time at most, and not two that touch the same files. If one reports back without the output of scripts/check.sh, send it back.
```

## 原則

- 每個任務的完成條件對應一個驗收測試（`tests/acceptance/`）或可重跑的檢查，不用主觀描述
- 有依賴的任務等前一個合併後再開始；同時進行的任務不碰相同檔案
- 回報沒有附 `scripts/check.sh` 與 `/verify-app` 的輸出就退回
- PR 只開不合併；合併由使用者在 GitHub 上做，並由 branch ruleset 要求 `check` 通過
