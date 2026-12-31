# setup-skills

按应用组织（`ide/`、`agent/`、`ade/`、`global-skills/`）并在 `role-explanation/` 下说明 agent 角色的技能集合：需要配置哪个应用，就用对应的 skill。

每个 skill 自包含，内部结构按应用自由定制；对外只保留最小契约：

1. 目录名即 skill 名，位于 `ide/`、`terminal/`、`agent/`、`ade/`、`global-skills/`、`role-explanation/` 等分类目录下。
2. 必须有 `SKILL.md`：触发条件、支持平台、前提、限制和用法。
3. 必须有一个明确的执行入口（脚本或明确写出的命令），让 AI agent 不需要猜。

## 同步原则

- 显式方向：`apply` 仓库 → 本机，`capture` 本机 → 仓库，由用户或 agent 主动触发。
- **不使用软链接/硬链接**，采用拷贝快照；写入前自动备份，并通过状态哈希检测本机漂移，避免误覆盖。
- 只操作白名单文件；不提交账号凭证、机器绝对路径、缓存、日志、会话或历史数据。
- 脚本默认只打印计划（dry-run），确认后才加 `--yes`。

## 当前包含

| 分类 | Skill | 平台 |
| --- | --- | --- |
| IDE | [`setup-zed`](./ide/setup-zed/SKILL.md) | macOS / Linux / Windows |
| Agent | [`setup-pi`](./agent/setup-pi/SKILL.md) | macOS / Linux / Windows |
| ADE | [`herdr`](./ade/herdr/SKILL.md) | macOS / Linux |
| Global Skills | [`setup-agent-skills`](./global-skills/setup-agent-skills/SKILL.md) | macOS / Linux / Windows |
| Role Explanation | [`pi-router`](./role-explanation/pi-router/SKILL.md) | macOS / Linux |

后续分类：

```text
ide/              # zed、vscode、cursor、jetbrains ...
terminal/         # ghostty、zsh、powershell ...
agent/            # codex、claude、pi ...
ade/              # AI/Agentic Development Environment（Herdr app + herdr-core 等）
global-skills/    # 跨 agent 的全局 skills（~/.agents/skills）
role-explanation/ # agent 角色说明（router / 子 Agent 等），只归档文档与模板
```

## 新增一个 skill

1. 在对应分类下新建目录（目录名即 skill 名，如 `terminal/setup-ghostty/`）。
2. 编写 `SKILL.md`，说明何时使用、支持平台、前提、命令和注意事项。
3. 放入配置本体与执行脚本；写入操作必须默认 dry-run、支持备份、可重复执行。
4. 更新本 README 的“当前包含”表格。
