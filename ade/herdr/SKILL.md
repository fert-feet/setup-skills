---
name: herdr
description: 备份、恢复或检查 Herdr 桌面应用（herdr-app / Herdr.app）与 herdr-core（hc）的配置：settings.json、keys.json、自定义 layouts 与 themes、config.toml 模板，以及 herdr-core 角色 skill。当用户要求配置/同步 Herdr 应用、键盘、布局、主题，或迁移到新机器时使用。支持 macOS / Linux（本机为 macOS）。
---

# herdr（Herdr 应用配置包）

本目录归档 **Herdr 应用**（不只 herdr-core skill）：`config/` 是仓库侧配置本体，按目标路径分目录。核心资产：
- `config/herdr-app/` → `~/.config/herdr-app/`（Herdr 桌面 app 的用户配置）
- `config/herdr-core/` → `~/.config/herdr-core/`（herdr-core `hc` CLI 的配置）
- `config/skills/herdr-core/SKILL.md` → `~/.agents/skills/herdr-core/SKILL.md`（或 `~/.pi/agent/skills/herdr-core/`，上游 herdr-core skill）

本机实测版本：Herdr.app `0.1.21`（bundle id `dev.herdr.app`，`/Applications/Herdr.app`）；herdr-core `hc 0.1.23`。

## 文件映射（config/ → 生效路径）

| 本包文件 | 目标路径 | 性质 |
| --- | --- | --- |
| `config/herdr-app/settings.json` | `~/.config/herdr-app/settings.json` | 用户偏好：字体、字号、zoom、外观、gaps 等，热加载 |
| `config/herdr-app/keys.json` | `~/.config/herdr-app/keys.json` | 键位（`global` 58 项 + `terminal` 11 项），热加载 |
| `config/herdr-app/layouts/ghostty.json` | `~/.config/herdr-app/layouts/ghostty.json` | **自定义布局**（由 main.json 派生：window_blur、theme=catppuccin-frappe、透明色板、标题 Ghostty），热加载 |
| `config/herdr-app/themes/catppuccin-frappe.json` | `~/.config/herdr-app/themes/catppuccin-frappe.json` | **自定义主题**（被 ghostty 布局引用） |
| `config/herdr-core/config.toml.example` | `~/.config/herdr-core/config.toml` | **模板**（本机无实际 config.toml；仅按 `hc --skill` 列出已文档化键位） |
| `config/skills/herdr-core/SKILL.md` | `~/.agents/skills/herdr-core/SKILL.md` | 上游 herdr-core skill 正文 + 部署注记 |

## 部署 / 恢复

以 `$HOME` 为根（不要用软链接）：

```sh
mkdir -p ~/.config/herdr-app/layouts ~/.config/herdr-app/themes ~/.agents/skills/herdr-core
cp config/herdr-app/settings.json ~/.config/herdr-app/
cp config/herdr-app/keys.json ~/.config/herdr-app/
cp config/herdr-app/layouts/ghostty.json ~/.config/herdr-app/layouts/
cp config/herdr-app/themes/catppuccin-frappe.json ~/.config/herdr-app/themes/
cp config/skills/herdr-core/SKILL.md ~/.agents/skills/herdr-core/
# 可选：启用 herdr-core 配置模板
mkdir -p ~/.config/herdr-core && cp config/herdr-core/config.toml.example ~/.config/herdr-core/config.toml
```

依赖与前提：
- `hc` 在 PATH：macOS 安装位于 `~/.local/share/herdr-core/current/Contents/MacOS/herdr-core`，经 `~/.local/bin/hc` 软链暴露（`HC_INSTALL_DIR` 可改链接目录）。
- `herdr-app` 在 PATH：`/Applications/Herdr.app/Contents/MacOS/Herdr`，经 `~/.local/bin/herdr-app` 暴露。
- 字体 `Maple Mono NF CN`（settings/布局使用）需自行安装，否则回退。
- ghostty 布局依赖主题 `catppuccin-frappe`：两者一起拷贝，否则布局回退默认主题。
- 修改配置后如无效，app 保留上一份好的版本并写 `*.error`（`layout.error` / `keys.error` / `settings.error`）；`ctrl-alt-shift-escape` 可把布局与 keys.json 另存为 `*.reset-<time>` 回到 main；`herdr-app check <mod>` 校验 mod。

## 有意不归档（运行时状态 / 安装产物 / app 自带）

- `~/.local/share/herdr-core/`（安装本体 + `versions/` + `active/`）、`/Applications/Herdr.app`、`~/.local/bin/hc`、`~/.local/bin/herdr-app`：安装产物，用官方安装器，不提交。
- `~/.local/state/herdr-core/`（`terminals.json`、`screens/`、`core.json`、sockets、`holder.log`）：herdr-core 运行期状态。
- `~/.config/herdr-app/` 中由 app 自己写/重写的项：`view.json`、`shared.json`、`seen.json`、`window.json`、`windows.json`、`installed.json`、`update-notes.json`、`update-notes-media/`、`data/`、`telemetry/`、`frame/`、`icons/`、`herdr-app.sock`、`layouts/.state/`。
- app 生成的文档/类型：`AGENTS.md`、`herdr.d.ts`、`gpui-kit.d.ts`（每次启动按版本重写）。
- **自带 mods 与自带布局/主题**：`mods/*`（全部是随 app 分发的内置 mod，`installed.json` 记录其哈希）、`layouts/main.json`、`layouts/terminals.json`、`layouts/win98.json` + `win98.svg`、`themes/atom-one-dark.json`、`themes/win98.json`（均随 app 分发，升级会被更新；只归档了用户新增的 `layouts/ghostty.json` 与 `themes/catppuccin-frappe.json`）。`programs.json`、`AGENTS.local.md` 本机不存在。
- 其它：`~/.herdr/worktrees`（默认 worktree 目录，无配置）、`~/Library/Preferences/dev.herdr.app.plist`（macOS 系统状态，仅 1 个布尔项）、`hc machine` 表（`hc machine ls` 为空）。

## 安全 / 脱敏

- 归档的 4 个配置文件均不含密钥、token、账号、主机或私有凭据（`settings.json` 仅外观/字体偏好，`keys.json` 仅键位，布局/主题为颜色与结构），按原样提交，未做占位替换。
- `config.toml.example` 仅为注释模板（draft_wait / notes / shell / restore_screen / [worktrees]），凭据类配置（如 `TYPESAFE_API_KEY` 等）不在此文件，勿写入。
- 本机 `~/.config/herdr-app/AGENTS.md` 是 app 自带参考手册（约 95 KB），不随仓库分发。

## 概念区分

- `herdr-app` = macOS/Linux 桌面窗口（spaces/tabs/panes 外观与交互，读 `~/.config/herdr-app`）。
- `herdr-core`（`hc`）= 终端/agent 常驻核心（读 `~/.config/herdr-core`，状态在 `~/.local/state/herdr-core`）。
- 二者独立安装、配置互不相通（app 不读 `config.toml`）；完整 `hc` 用法跑 `hc --skill`（约 22 KB），窗口操作跑 `herdr-app --skill`。
