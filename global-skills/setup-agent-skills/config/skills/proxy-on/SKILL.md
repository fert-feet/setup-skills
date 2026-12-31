---
name: proxy-on
description: Turn on the local FreeCat proxy (127.0.0.1:7892, HTTP+SOCKS5) when a command or fetch of an external host fails with a network error (timeout, connection refused/reset, DNS or TLS failure, unreachable host). Use for curl/pip/npm/git/web downloads that cannot reach the network directly. Do not use for HTTP 401/403/404/5xx (server was reached) or for localhost. Works on Windows (PowerShell) and macOS (zsh).
---

# proxy-on

本地代理监听 `127.0.0.1:7892`（HTTP + SOCKS5），默认关闭，需要时在**同一进程**里临时开启。

## 平台版本

### Windows（PowerShell）

`proxy_on` 是 PowerShell 函数，定义在 `%USERPROFILE%\Documents\PowerShell\profile.ps1`。设置：

- `http_proxy`、`https_proxy`、`HTTP_PROXY`、`HTTPS_PROXY` → `http://127.0.0.1:7892`
- `all_proxy`、`ALL_PROXY` → `socks5://127.0.0.1:7892`
- `no_proxy`、`NO_PROXY` → `localhost,127.0.0.1,::1,*.local`
- `GIT_SSH_COMMAND` → 通过 `connect -S 127.0.0.1:7892` 代理 SSH

### macOS（zsh）

`proxy_on`、`proxy_off`、`proxy_status` 是 zsh 函数，定义在 `~/.zshrc`，`PROXY_HOST=127.0.0.1`、`PROXY_PORT=7892`。设置：

- `http_proxy`、`https_proxy` → `http://127.0.0.1:7892`
- `all_proxy` → `socks5://127.0.0.1:7892`
- `no_proxy` → `localhost,127.0.0.1,::1`

## Steps

1. 先确认代理在监听：
   - Windows：`netstat -ano | grep 7892`（或 `findstr 7892`）
   - macOS：`lsof -nP -iTCP:7892 -sTCP:LISTEN`（或 `nc -z 127.0.0.1 7892`）
   若没有监听，直接汇报原始错误，不要重试。

2. 在**同一进程**中重新执行原命令（环境变量不会跨工具调用保留）：
   - **Windows PowerShell**（profile 自动加载）：
     ```powershell
     proxy_on; <command>
     ```
     从其他 shell：
     ```bash
     powershell -Command "proxy_on; <command>"
     ```
   - **macOS zsh**（profile 自动加载，若当前是非交互 shell 先 source）：
     ```zsh
     source ~/.zshrc  # 仅首次需要
     proxy_on; <command>
     ```
     也可新开交互 shell 执行：`zsh -ic "proxy_on; <command>"`。
   - **Bash / Git Bash**（两平台通用，`proxy_on` 未必可用，内联环境变量）：
     ```bash
     export HTTP_PROXY=http://127.0.0.1:7892 HTTPS_PROXY=http://127.0.0.1:7892 http_proxy=http://127.0.0.1:7892 https_proxy=http://127.0.0.1:7892 ALL_PROXY=socks5://127.0.0.1:7892 all_proxy=socks5://127.0.0.1:7892 NO_PROXY=localhost,127.0.0.1,::1,*.local no_proxy=localhost,127.0.0.1,::1,*.local
     ```
     单条命令可直接在命令前加这些变量（不 export）。
   - Git over SSH 可选代理：
     - Windows：`GIT_SSH_COMMAND='ssh -o ProxyCommand="connect -S 127.0.0.1:7892 %h %p"'`
     - macOS：`GIT_SSH_COMMAND='ssh -o ProxyCommand="nc -X 5 -x 127.0.0.1:7892 %h %p"'`

3. 验证连通性：
   ```bash
   curl -sI --max-time 8 -x http://127.0.0.1:7892 https://www.google.com
   ```
   任何 HTTP 状态码都说明代理可用。

4. 如果走代理仍然失败，停止并汇报原始错误，不要循环重试。
