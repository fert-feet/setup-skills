---
name: setup-agent-skills
description: 配置、同步、备份或检查跨 agent 的全局 skills（`~/.agents/skills/`）：自维护 skill 的整份快照与第三方 skill 的来源/哈希清单。当用户要求保存、应用或检查全局技能，或迁移到新机器时使用。支持 macOS / Linux / Windows。
---

# setup-agent-skills

把本目录看作**全局 skill 配置包**：`config/` 是仓库侧本体，`scripts/sync.py` 负责在本机与仓库之间**拷贝**同步（不使用软链接）。

## 目标路径

全局 skill 目录默认为 `~/.agents/skills`（macOS / Linux / Windows 相同；若设置了 `AGENTS_SKILLS_DIR` 则以它为准）。脚本负责解析路径，不要自行猜测或改写。

## 命令

在本 skill 目录（`global-skills/setup-agent-skills/`）内运行：

- 查看状态（只读）：`python scripts/sync.py status [--json]`
- 应用计划：`python scripts/sync.py apply --dry-run`
- 确认应用：`python scripts/sync.py apply --yes`
- 采集计划：`python scripts/sync.py capture --dry-run`
- 确认采集：`python scripts/sync.py capture --yes`

## 纳管内容

- `config/skills/`：**自维护 skill 快照**，一个子目录即一个 skill（含 `SKILL.md` 与附属文件）。`apply` 时写入 `~/.agents/skills/`，`capture` 时回收本机改动；本机独有的 skill 会以 `untracked` 提示，可 `capture` 收录。
- `config/third-party.json`：**第三方 skill 清单**，只记录名字、来源与逐文件哈希（文本按 LF 归一化后哈希），**不保存正文**。
  - `status` 对比本机内容与清单哈希，列出 modified / added / removed；不一致只提示，不阻塞 `apply`。
  - `capture --yes` 只刷新哈希清单，不拷贝第三方正文进仓库。
  - 第三方 skill 应通过其上游方式安装/更新（如 `modern-web-guidance` 走 npm），本脚本不负责安装。

当前已记录（自维护）：`proxy-on`、`herdr-core`。

当前第三方清单：`create-verification-skill`、`maintain-verification-skill`、`modern-web-guidance`、`unslop`。

## 有意不同步

- 第三方 skill 正文与 guide 数据（体积大、随上游更新，只记哈希清单）。
- 项目级 `.agents/skills/`（随项目仓库管理）。
- 带 `.pebrel-managed` 侧车标记的自动生成文件/目录。
- 运行期缓存、日志、`node_modules`、`__pycache__` 等（脚本按忽略名单跳过）。

## 工作规则

- `apply` / `capture` 先跑 `--dry-run`，把计划或 diff 给用户看，得到确认后才加 `--yes`。
- 状态出现 `machine-drift` 或 `conflict` 时脚本会中止写入；不要擅自加 `--force`，先让用户选择是 `capture` 回收本机改动，还是强制覆盖。
- 写入前自动备份到 `%LOCALAPPDATA%\setup-skills\backups`（或 `$XDG_STATE_HOME/setup-skills/backups`），状态哈希存在同目录 `state/setup-agent-skills.json`。
- 脚本会做基本密钥扫描；若提示疑似密钥，停止并把情况告知用户，不要复制或展示可疑内容。
- 脚本不操作 git、不安装软件；需要提交时由用户确认后另行提交。
