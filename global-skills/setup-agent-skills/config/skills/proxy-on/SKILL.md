---
name: proxy-on
description: Turn on the local FreeCat proxy (127.0.0.1:7892, HTTP+SOCKS5) when a command or fetch of an external host fails with a network error (timeout, connection refused/reset, DNS or TLS failure, unreachable host). Use for curl/pip/npm/git/web downloads that cannot reach the network directly. Do not use for HTTP 401/403/404/5xx (server was reached) or for localhost.
---

# proxy-on

`proxy_on` is a PowerShell function (`%USERPROFILE%\Documents\PowerShell\profile.ps1`). It sets `http_proxy`, `https_proxy`, `HTTP_PROXY`, `HTTPS_PROXY` to `http://127.0.0.1:7892`, `all_proxy`/`ALL_PROXY` to `socks5://127.0.0.1:7892`, `no_proxy`/`NO_PROXY` to `localhost,127.0.0.1,::1,*.local`, and `GIT_SSH_COMMAND` via `connect -S 127.0.0.1:7892`. Proxy is off by default.

## Steps

1. If direct attempt failed with a network error, check the proxy is running: `netstat -ano | grep 7892` (or `netstat -ano | findstr 7892`). If nothing listens, report the original error — do not retry.
2. Re-run the same command with the proxy applied in the **same process** (env vars do not persist between tool calls):

**PowerShell** (profile loads automatically):
```powershell
proxy_on; <command>
```
From another shell:
```bash
powershell -Command "proxy_on; <command>"
```

**Bash / Git Bash** (`proxy_on` is not defined there — inline the env vars):
```bash
export HTTP_PROXY=http://127.0.0.1:7892 HTTPS_PROXY=http://127.0.0.1:7892 http_proxy=http://127.0.0.1:7892 https_proxy=http://127.0.0.1:7892 ALL_PROXY=socks5://127.0.0.1:7892 all_proxy=socks5://127.0.0.1:7892 NO_PROXY=localhost,127.0.0.1,::1,*.local no_proxy=localhost,127.0.0.1,::1,*.local
```
For a single command, prefix the vars instead of exporting. For git over SSH, also add `GIT_SSH_COMMAND='ssh -o ProxyCommand="connect -S 127.0.0.1:7892 %h %p"'`.
3. Verify connectivity: `curl -sI --max-time 8 -x http://127.0.0.1:7892 https://www.google.com` (any HTTP status means the proxy works).
4. If the proxied attempt also fails, stop and report the original error; do not loop.
