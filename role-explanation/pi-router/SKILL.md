---
name: pi-router
description: 说明并复用 pi 的 router / 执行者子 Agent 角色：本目录收录 router 角色的 AGENTS.md、ROUTER.md、SUBAGENT.md 及 dispatch/start 脚本，并说明如何落到某个项目根目录。当用户询问 router agent 角色、子 Agent 派活方式，或要在新项目里搭同样的 router 结构时使用。支持 macOS / Linux（zsh + herdr-core）。
---

# pi-router（角色说明包）

本目录是 **角色说明包**，不是自动同步脚本：`config/` 是仓库侧的文档与脚本本体，对应某个项目根目录下的实际布局。原始出处：`/Users/ky2fe/Project`（该目录不是 git 仓库，故归档在本仓库的 `role-explanation/` 分类下）。

## 角色分工

- **router agent**：在项目根目录启动的普通 `pi` 会话；不亲自干活，只用 `bash` 调 `hc`（herdr-core）或 `.pi/router/dispatch.sh` 创建/复用子 Agent 派活，等结果后向用户汇报。规则在 `config/router/ROUTER.md`。
- **执行者子 Agent**：由 `dispatch.sh` 以 `PI_SUBAGENT=1` + `--append-system-prompt .pi/router/SUBAGENT.md` 启动的 `pi` 会话；自己动手完成任务并汇报，禁止再派活。规则在 `config/router/SUBAGENT.md`。
- `config/AGENTS.md` 是项目根目录指引：把根目录会话视为 router，并指向 `.pi/router/ROUTER.md` 与例外条款。

## 文件映射（config/ → 项目根目录）

| 本包文件 | 目标位置 |
| --- | --- |
| `config/AGENTS.md` | `<项目>/AGENTS.md` |
| `config/router/ROUTER.md` | `<项目>/.pi/router/ROUTER.md` |
| `config/router/SUBAGENT.md` | `<项目>/.pi/router/SUBAGENT.md` |
| `config/router/dispatch.sh` | `<项目>/.pi/router/dispatch.sh`（可执行） |
| `config/router/start-router.sh` | `<项目>/.pi/router/start-router.sh`（可执行） |

## 落地到新项目

以 `$ROOT` 表示项目根：

```sh
mkdir -p "$ROOT/.pi/router"
cp config/AGENTS.md "$ROOT/AGENTS.md"   # 已有 AGENTS.md 时先合并，不要直接覆盖
cp config/router/* "$ROOT/.pi/router/"
chmod +x "$ROOT/.pi/router/dispatch.sh" "$ROOT/.pi/router/start-router.sh"
```

- 文档与脚本里的 `ROOT=/Users/ky2fe/Project` 是原始机器的项目根目录，复用到其它机器/目录时按 `$ROOT` 改写（`dispatch.sh`、`start-router.sh` 顶部各一处）。
- `dispatch.sh` 还硬编码了 fnm 的 `NODE_BIN`，按本机 node 路径调整。

## 用法要点

详见 `config/router/ROUTER.md`，摘要：

- 派活（复用或新建 + 等待）：`.pi/router/dispatch.sh <项目|root> "任务"`
- 路由表：`.pi/router/dispatch.sh --list`
- 换执行器：`--agent codex|claude|pi`
- 严格 router 模式：`.pi/router/start-router.sh`（仅 bash 工具、不加载 AGENTS.md）

## 限制与注意

- 依赖 herdr-core 的 `hc`（见 `~/.agents/skills/herdr-core` 或 `hc --skill`）与 zsh。
- 子 Agent 护栏：`PI_SUBAGENT=1` 时 `dispatch.sh` 直接拒绝再派活。
- 本包只做说明与模板；不自动改写项目文件，也不操作用户的 git。
