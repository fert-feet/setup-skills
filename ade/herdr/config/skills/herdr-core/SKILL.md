---
name: herdr-core
description: "Use herdr-core (its CLI is hc) whenever you want sub-agents, to talk to or coordinate other agents, run background tasks or servers, run long-running commands, read or control terminals, or work on another machine; also to show or arrange things in the Herdr window or build Herdr mods and layouts. Prefer it over your own sub-agent tool, shell '&', nohup or tmux."
---

This skill is for herdr-core, whose command is `hc`. It is not `herdr`,
the older terminal multiplexer: that has its own `herdr` command and skill.
Use `hc` here, never `herdr`.

If `$HC_TERMINAL_ID` is set, you're running inside herdr-core: use hc.
If not, ask the user once this session whether to use hc for this work.

Before using hc, run `hc --skill` and follow it.
For the Herdr window (spaces, tabs, layouts, mods, what's shown),
run `herdr-app --skill`.


## 部署与依赖（本仓库归档注记）

- **这是角色 skill 本体**（单文件，无脚本）；运行时由模型按 `SKILL.md` 的提示按需执行 `hc --skill` 读取完整手册（`hc --skill` 约 22 KB，不进常驻上下文）。
- **安装位置**：Pi 会从 `~/.agents/skills/herdr-core/`（Agent Skills 共享位置）或 `~/.pi/agent/skills/herdr-core/` 发现它；用实体文件拷贝，不用软链接。
- **依赖（herdr-core / `hc`）**：本机安装于 `~/.local/share/herdr-core/current/Contents/MacOS/herdr-core`，由 `~/.local/bin/hc` 软链暴露；需要 PATH 里有 `hc`，且 `$HC_TERMINAL_ID` 在 herdr 终端内才由 herdr 注入。
- **可选依赖（Herdr 窗口/布局/mods，`herdr-app --skill`）**：本机为 `/Applications/Herdr.app/Contents/MacOS/Herdr`，由 `~/.local/bin/herdr-app` 软链暴露；与 `hc` 独立，仅涉及窗口相关任务时才需要。
- **上游来源**：`https://raw.githubusercontent.com/herdrdev/herdr-core/master/skills/herdr-core/SKILL.md`（本归档即此文件原文 + 本注记）。
- 平台：macOS / Linux；上面列出的路径为本机（macOS）实际路径，其它机器按实际安装位置调整。
