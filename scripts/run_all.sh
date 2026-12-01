#!/usr/bin/env bash
# Start the web study on the Mac mini: two engines (localhost only) + the portal.
# Safe to run again: anything already running is left alone.
# Expose only the portal:  tailscale funnel --bg 8000
# Easiest: scripts/start_console.sh (or double-click 啟動控制台.command) does all of it.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="${PY:-$ROOT/.venv/bin/python}"
[ -x "$PY" ] || PY=python3
mkdir -p "$ROOT/runs/logs"
for d in A B portal; do
  [ -f "$ROOT/runs/$d/.env" ] || { echo "missing runs/$d/.env (copy .env.example)"; exit 1; }
done
[ -f "$ROOT/runs/participants.json" ] || { echo "missing runs/participants.json"; exit 1; }
port() {  # dir, default
  local p; p="$(grep -E '^PORT=' "$ROOT/runs/$1/.env" | tail -1 | cut -d= -f2 | tr -d '[:space:]')" || true
  echo "${p:-$2}"
}
start() {  # dir, module, health path, default port
  local p; p="$(port "$1" "$4")"
  if curl -sf -m 3 "http://127.0.0.1:$p$3" >/dev/null; then echo "$1 already running (port $p)"; return; fi
  # only the server goes to the background, with no tie to this terminal (or to the console's call)
  (cd "$ROOT/runs/$1" || exit 1; PYTHONPATH="$ROOT" nohup "$PY" -m "$2" >> "$ROOT/runs/logs/$1.out" 2>&1 < /dev/null &)
  echo "started $1 ($2, port $p)"
}
start A study.engine_server /health 8001
start B study.engine_server /health 8002
start portal study.portal / 8000
