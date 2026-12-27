#!/bin/zsh
# Router session launcher: the router gets ONE tool, bash.
# Everything else (read/edit/write/fabric/web/mcp) stays off.
# -nc: don't load AGENTS.md (routing rules live in ROUTER.md, injected below).
# Sub-Agents are started by .pi/router/dispatch.sh with plain `pi` (full tools, AGENTS.md loaded).
ROOT=/Users/ky2fe/Project
exec pi --no-tools --tools bash -nc --append-system-prompt "$ROOT/.pi/router/ROUTER.md" "$@"
