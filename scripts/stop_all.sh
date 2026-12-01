#!/usr/bin/env bash
# Stop the two engines and the portal (found by their listening ports).
# The gemma server is left running; add --gemma to stop it too.
# Never `pkill mlx_vlm`: other people's models run on this Mac as well.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
port() { local p; p="$(grep -E '^PORT=' "$ROOT/runs/$1/.env" 2>/dev/null | tail -1 | cut -d= -f2 | tr -d '[:space:]')"; echo "${p:-$2}"; }
stop_port() {  # name, port
  local pids; pids="$(lsof -ti "tcp:$2" -sTCP:LISTEN 2>/dev/null)"
  if [ -n "$pids" ]; then kill $pids && echo "stopped $1 (port $2)"; else echo "$1 was not running"; fi
}
stop_port portal "$(port portal 8000)"
stop_port A "$(port A 8001)"
stop_port B "$(port B 8002)"
[ "${1:-}" = "--gemma" ] && stop_port gemma 8095
exit 0
