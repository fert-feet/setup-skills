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
- 包改动 overlay 计划：`python scripts/sync.py capture-package <包名> --dry-run`
- 确认包改动 overlay：`python scripts/sync.py capture-package <包名> --yes`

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

## 已安装 npm package 的本地改动（overlay）

Pi 的 npm package 安装在 `~/.pi/agent/npm/node_modules/<包名>`。直接改那里的源码可以被本 skill 记录，但**不整目录同步 `node_modules`**，而是按包保存相对上游发布版的差异文件：

```text
config/package-overlays/<包名>/
├── _meta.json          # 包名、版本、每个文件的 base/overlay 哈希
└── files/...           # 新增或修改的文件快照
```

- 首次或大范围修改包：运行 `capture-package <包名>`。脚本用 `npm pack <包名>@<已安装版本>` 下载上游原始包并做全量比对（需要网络和 npm），只把新增/修改/删除记录到 overlay。
- 已跟踪的 overlay 文件再次修改：直接运行 `capture` 即可刷新（无需网络）；修改了包内其他文件则仍需 `capture-package <包名>`。
- `apply` 时：
  - 包未安装（`package-missing`）：跳过并提示；先启动 Pi 或执行 `pi update --extensions` 安装插件，再重新 apply。
  - 文件是上游原始内容（哈希等于 `_meta.json` 的 `base`）：备份后用 overlay 覆盖。
  - 版本不匹配（`version-mismatch`）或文件已被进一步改动（`drift`）：默认中止，先重新 `capture-package` 或确认后 `--force`。
- 建议在 `settings.json` 的 `packages` 中给改动过的包固定版本（如 `npm:pi-open-tui@0.5.2`），避免自动升级后 overlay 版本失配。

当前已记录：`pi-open-tui@0.5.2` 的本地修改（`extensions/open-tui/` 下 7 个文件，包括 CNY 费用换算与 DeepSeek 价格逻辑、Working 字样的 shimmer 动画）。

## 有意不同步

以下内容与机器、账号或运行期状态绑定，不放入仓库：

- `auth.json`：API key / OAuth 凭证，绝不提交；在新机器上手动登录或使用环境变量。
- `models-store.json`：模型目录运行期缓存。
- `sessions/`：会话历史。
- `install/`、`bin/`：Pi 自身安装与占位程序。
- `npm/`：由 settings 中的 `packages` 自动安装的依赖；不提交 `node_modules` 整目录，用户改动通过 `package-overlays/` 记录。
- `pi-web-access/` 等插件自己的运行期状态目录。
- `~/.agents/skills/`：跨 agent 共享 skills 目录，由 `global-skills/setup-agent-skills` 管理。
- 任意 `.pebrel-managed` 标记的文件/目录（由 Pebrel 自动生成）。
- 项目级 `.pi/settings.json` 等配置（随项目仓库管理）。

## 工作规则

- `apply` / `capture` / `capture-package` 先跑 `--dry-run`，把计划或 diff 给用户看，得到确认后才加 `--yes`。
- 状态出现 `machine-drift` 或 `conflict` 时脚本会中止写入；不要擅自加 `--force`，先让用户选择是 `capture` 回收本机改动，还是强制覆盖。
- 脚本会做基本密钥扫描；若提示疑似密钥，停止并把情况告知用户，不要复制或展示可疑内容。
- 应用后如果 `packages` 有变化，提醒用户重启 Pi 或执行 `pi update --extensions` 触发插件安装。
- 脚本不操作 git、不安装软件；需要提交时由用户确认后另行提交。
