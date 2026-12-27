#!/bin/zsh
# hc sub-agent router: reuse or create a pi sub-agent per project dir, then dispatch a task.
# usage: dispatch.sh --list
#        dispatch.sh [--agent pi|codex|claude] <project|root|abs-dir> <task...>
set -u
ROOT=/Users/ky2fe/Project

# --- 硬护栏：子 Agent 不允许再创建子 Agent
if [[ -n ${PI_SUBAGENT:-} ]]; then
  print -ru2 -- "dispatch.sh: 你是子 Agent（PI_SUBAGENT=1），请直接完成自己的任务，不要再创建子 Agent。"
  exit 3
fi

EXEC_PREFIX='【执行者模式】你是子 Agent，不要用 dispatch.sh / hc 创建子 Agent，直接用工具完成自己的任务。任务：'
ROUTER_TERM=${ROUTER_TERM:-${HC_TERMINAL_ID:-t13}}
NODE_BIN=/Users/ky2fe/.local/share/fnm/node-versions/v24.22.3/installation/bin

resolve_dir() {
  local t=$1
  if [[ $t == "root" || $t == "." ]]; then print -r -- $ROOT; return; fi
  if [[ -d "$ROOT/$t" ]]; then print -r -- "$ROOT/$t"; return; fi
  if [[ -d "$t" ]]; then print -r -- "$(cd "$t" && pwd)"; return; fi
  print -ru2 -- "unknown project: $t"
  print -ru2 -- "candidates:"
  ls -1 $ROOT >&2
  exit 2
}

# address<TAB>name<TAB>status<TAB>cwd for every live terminal
live_agents() {
  hc ls --json 2>/dev/null | /usr/bin/python3 -c '
import json,sys
d = json.load(sys.stdin)
for t in d.get("terminals", []):
    st = t.get("status") or {}
    if isinstance(st, dict):
        st = st.get("state", "")
    print("%s\t%s\t%s\t%s\t%s" % (t.get("address"), t.get("name") or "-", st, t.get("cwd", ""), t.get("agent") or "-"))
'
}

if [[ "${1:-}" == "--list" ]]; then
  printf "%-6s %-26s %-8s %-6s %s\n" ADDR NAME STATUS AGENT CWD
  live_agents | while IFS=$'\t' read -r a n s c ag; do
    [[ $a == $ROUTER_TERM ]] && continue
    printf "%-6s %-26s %-8s %-6s %s\n" "$a" "$n" "$s" "$ag" "$c"
  done
  exit 0
fi

AGENT=${SUBAGENT_AGENT:-pi}
while [[ "${1:-}" == "--agent" ]]; do
  AGENT=${2:-}
  [[ -z $AGENT ]] && { print -ru2 -- "dispatch.sh: --agent 需要一个值 (pi|codex|claude)"; exit 2; }
  shift 2
done
case $AGENT in
  pi|codex|claude) ;;
  *) print -ru2 -- "unknown agent: $AGENT (pi|codex|claude)"; exit 2 ;;
esac

target=${1:-}; shift || true
task=$*
if [[ -z $target || -z $task ]]; then
  print -ru2 -- "usage: dispatch.sh [--agent pi|codex|claude] <project|root|abs-dir> <task...>"
  exit 2
fi
dir=$(resolve_dir $target) || exit 2
key=$(basename $dir)
[[ $dir == $ROOT ]] && key=root

# 复用只适用于 pi（codex / claude 是一次性非交互进程，结束即退出，无法 send 复用）
found=$(live_agents | while IFS=$'\t' read -r a n s c ag; do
  [[ $a == $ROUTER_TERM ]] && continue
  [[ $AGENT == pi && $ag == pi && $c == $dir ]] && print -r -- "$a|$n|$s"
done)

addr=""; idle=0
while IFS='|' read -r a n s; do
  [[ -z $a ]] && continue
  if [[ $s != working ]]; then addr=$a; idle=1; break; fi
  [[ -z $addr ]] && addr=$a
done <<< "$found"

if [[ -n $addr && $idle == 1 ]]; then
  print -ru2 -- "[dispatch] reuse $addr ($key, idle)"
  hc send $addr "${EXEC_PREFIX}${task}" --wait --timeout 900 --json
  exit $?
fi

base=$key
[[ $AGENT != pi ]] && base=$key-$AGENT
name=$base; c=2
while live_agents | cut -f2 | grep -qx "$name"; do name="$base-$c"; c=$((c+1)); done
if [[ -n $addr ]]; then print -ru2 -- "[dispatch] $key busy at $addr, starting $name"; fi

fulltask="${EXEC_PREFIX}${task}"
if [[ $AGENT == pi ]]; then
  cmd="export PATH=$NODE_BIN:\$PATH; export PI_SUBAGENT=1; exec pi --append-system-prompt $ROOT/.pi/router/SUBAGENT.md ${(qq)task}"
elif [[ $AGENT == codex ]]; then
  cmd="export PATH=$NODE_BIN:\$PATH; exec codex exec --skip-git-repo-check --sandbox workspace-write --config 'approval_policy=\"never\"' -- ${(qq)fulltask}"
else
  cmd="export PATH=$NODE_BIN:\$PATH; exec claude -p ${(qq)fulltask} --permission-mode ${SUBAGENT_CLAUDE_MODE:-acceptEdits}"
fi

out=$(hc run --bg --json --parent $ROUTER_TERM --no-notify --name $name --cwd $dir \
  --label role=subagent --label agent=$AGENT --label project=$key --label router=$ROUTER_TERM \
  /bin/zsh -lc "$cmd" 2>&1) || { print -ru2 -- "$out"; exit 1 }
new=$(print -r -- "$out" | /usr/bin/python3 -c 'import json,sys;print(json.load(sys.stdin)["address"])' 2>/dev/null)
if [[ -z $new ]]; then print -ru2 -- "spawn failed: $out"; exit 1; fi
print -ru2 -- "[dispatch] created $new ($name) in $dir"
hc wait $new --timeout 900 --json
