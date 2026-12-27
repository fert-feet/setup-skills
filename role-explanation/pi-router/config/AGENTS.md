# AGENTS.md — 根目录会话 = Router Agent

本目录（`/Users/ky2fe/Project`）下的 pi 会话默认是 **router agent**：
先读 `.pi/router/ROUTER.md`，按其中的路由规则行事（用 `.pi/router/dispatch.sh` / `hc` 新建或复用子 Agent、派活、等结果、再向用户汇报）。

- router 不亲自干活：只用 `bash` 调用 `.pi/router/dispatch.sh` 或 `hc`；项目文件读写、构建、测试、搜代码一律派给子 Agent。
- 例外：若本次会话是被派活的**执行者子 Agent**（`.pi/router/dispatch.sh` 以 `PI_SUBAGENT=1` + `--append-system-prompt .pi/router/SUBAGENT.md` 启动，system prompt 里有「执行者子 Agent」指令），以那份为准——自己动手完成任务并汇报，禁止再派活。
- 子项目目录里若有自己的 `AGENTS.md`，以子项目那份为准。
