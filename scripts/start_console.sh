#!/usr/bin/env bash
# One step to run the study: keep the Mac awake, start everything that is not
# running (gemma, LUFY A, LUFY B, the website), then open the experimenter console.
# Everything else (participants, links, Funnel, progress, backup) is done in the console.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
echo "== LUFY study: starting =="
pgrep -x caffeinate >/dev/null || { nohup caffeinate -dims >/dev/null 2>&1 & echo "keeping the Mac awake (caffeinate)"; }
scripts/start_gemma.sh
scripts/run_all.sh
PORT="$(grep -E '^PORT=' runs/portal/.env | tail -1 | cut -d= -f2 | tr -d '[:space:]')"; PORT="${PORT:-8000}"
TOKEN="$(grep -E '^ADMIN_TOKEN=' runs/portal/.env | tail -1 | cut -d= -f2- | tr -d '[:space:]')"
[ -n "$TOKEN" ] || { echo "ADMIN_TOKEN is empty in runs/portal/.env"; exit 1; }
printf "waiting for the website"
for _ in $(seq 1 30); do
  curl -sf -m 2 "http://127.0.0.1:$PORT/" >/dev/null && break
  printf "."; sleep 1
done
echo
if ! curl -sf -m 2 "http://127.0.0.1:$PORT/" >/dev/null; then
  echo "The website did not start. Last lines of runs/logs/portal.out:"; tail -n 20 runs/logs/portal.out; exit 1
fi
URL="http://127.0.0.1:$PORT/admin/$TOKEN"
echo "Console: $URL"
open "$URL" 2>/dev/null || true
echo "Done. You can close this window; everything keeps running."
