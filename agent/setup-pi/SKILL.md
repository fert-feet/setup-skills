---
name: setup-pi
description: 配置、同步、备份或检查 Pi 编码代理（pi）的用户配置、插件配置、extensions 和 skills。当用户要求应用、保存或检查 pi 配置/插件/技能时使用。支持 macOS、Linux、Windows。
---

# setup-pi

把本目录看作 Pi 用户配置包：`config/` 是仓库侧配置本体，`scripts/sync.py` 负责在本机与仓库之间**拷贝**同步（不使用软链接）。

## 目标路径

Pi 的用户配置目录默认为 `~/.pi/agent`（macOS / Linux / Windows 相同；若设置了 `PI_CODING_AGENT_DIR` 则以它为准）。脚本负责解析路径，不要自行猜测或改写。

## 命令

在本 skill 目录（`agent/setup-pi/`）内运行：

- 查看状态（只读）：`python scripts/sync.py status [--json]`
- 应用计划：`python scripts/sync.py apply --dry-run`
- 确认应用：`python scripts/sync.py apply --yes`
- 采集计划：`python scripts/sync.py capture --dry-run`
- 确认采集：`python scripts/sync.py capture --yes`

## 纳管内容

顶层文件（存在才同步，目标机独有文件会以 `untracked` 提示，可 capture 回收）：

- `settings.json`：Pi 用户设置与插件包声明（`packages`）。capture 时自动剔除 `lastChangelogVersion`、`extensionChangelogVersions` 等运行期字段；apply 时保留本机已有的这些字段。
- `keybindings.json`、`mcp.json`、`models.json`
- `AGENTS.md`、`AGENTS.override.md`、`SYSTEM.md`、`APPEND_SYSTEM.md`
- 插件配置文件：`open-tui.json`（pi-open-tui）、`web-search.json`（pi-web-access）

目录树（按文件逐个拷贝与比对）：

- `extensions/`：自己维护的 Pi 扩展；带 `.pebrel-managed` 侧车标记的自动生成扩展自动跳过。
- `skills/`：自己维护的 Pi skills（放 `SKILL.md` 目录或支持的 standalone Markdown）。
- `prompts/`、`themes/`。

如果新增了其他顶层插件配置文件，把文件名加入 `scripts/sync.py` 的 `MANAGED_FILES` 即可。

## 有意不同步

以下内容与机器、账号或运行期状态绑定，不放入仓库：

- `auth.json`：API key / OAuth 凭证，绝不提交；在新机器上手动登录或使用环境变量。
- `models-store.json`：模型目录运行期缓存。
- `sessions/`：会话历史。
- `install/`、`bin/`：Pi 自身安装与占位程序。
- `npm/`：由 settings 中的 `packages` 自动安装的依赖，不提交 `node_modules`。
- `pi-web-access/` 等插件自己的运行期状态目录。
- `~/.agents/skills/`：跨 agent 共享 skills 目录，由对应工具或单独的 skill 管理。
- 任意 `.pebrel-managed` 标记的文件/目录（由 Pebrel 自动生成）。
- 项目级 `.pi/settings.json` 等配置（随项目仓库管理）。

## 工作规则

- `apply` / `capture` 先跑 `--dry-run`，把计划或 diff 给用户看，得到确认后才加 `--yes`。
- 状态出现 `machine-drift` 或 `conflict` 时脚本会中止写入；不要擅自加 `--force`，先让用户选择是 `capture` 回收本机改动，还是强制覆盖。
- 脚本会做基本密钥扫描；若提示疑似密钥，停止并把情况告知用户，不要复制或展示可疑内容。
- 应用后如果 `packages` 有变化，提醒用户重启 Pi 或执行 `pi update --extensions` 触发插件安装。
- 脚本不操作 git、不安装软件；需要提交时由用户确认后另行提交。
