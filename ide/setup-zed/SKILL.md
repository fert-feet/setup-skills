---
name: setup-zed
description: 配置、同步、备份或检查 Zed 编辑器设置。当用户要求应用、保存或检查 Zed 配置时使用。支持 macOS、Linux、Windows。
---

# setup-zed

把本目录看作 Zed 配置包：`config/` 是仓库侧的配置本体，`scripts/sync.py` 负责在本机与仓库之间**拷贝**同步（不使用软链接）。

## 前提

- 本机已安装 Zed；未安装则说明并停止，不要代为安装。
- `config/settings.json` 使用字体 `Maple Mono NF CN`。未安装该字体时 Zed 会回退到可用字体，配置仍可正常加载；可提醒用户自行安装。

## 平台与目标路径

| 平台 | Zed 配置目录 |
| --- | --- |
| macOS / Linux | `~/.config/zed` |
| Windows | `%APPDATA%\Zed` |

目标路径由脚本解析，不要自行猜测或改写。

## 命令

在本 skill 目录（`ide/setup-zed/`）内运行：

- 查看状态（只读）：`python scripts/sync.py status [--json]`
- 应用计划：`python scripts/sync.py apply --dry-run`
- 确认应用：`python scripts/sync.py apply --yes`
- 采集计划：`python scripts/sync.py capture --dry-run`
- 确认采集：`python scripts/sync.py capture --yes`

## 工作规则

- `apply` / `capture` 先跑 `--dry-run`，把计划或 diff 给用户看，得到确认后才加 `--yes`。
- 状态出现 `machine-drift` 或 `conflict` 时脚本会中止写入；不要擅自加 `--force`，先让用户选择是 `capture` 回收本机改动，还是强制覆盖。
- 脚本会做基本密钥扫描；若提示疑似密钥，停止并把情况告知用户，不要复制或展示可疑内容。
- 脚本不操作 git、不安装软件或字体；需要提交或安装时，由用户确认后另行处理。

## 纳管文件

- `config/settings.json`：字体、保存、Vim、行号、Telemetry 和编辑器行为等通用设置。
- `config/keymap.json`：快捷键模板；当前没有启用自定义快捷键。

## 有意不同步

以下内容与具体机器、账号或已安装扩展绑定，不放入通用配置：

- Agent 沙箱中与当前用户主目录绑定的绝对写入路径。
- Agent 网络白名单和终端自动放行策略。
- DeepSeek 等默认模型及账号认证。
- `session.trust_all_worktrees` 工作区信任策略。
- Catppuccin 主题、图标扩展及其他需要单独安装的扩展配置。
- Zed Prompt 数据库、历史记录、缓存和日志。
