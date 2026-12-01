#!/usr/bin/env bash
# Serve the local reply model for the "gemma" route (OpenAI-compatible, localhost only).
# Port 8095: 8090 is taken by another service on this Mac mini.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MODEL="${GEMMA_MODEL:-mlx-community/gemma-4-26B-A4B-it-qat-4bit}"
PY="${MLX_PY:-$HOME/mlx-env/bin/python}"
if curl -sf http://127.0.0.1:8095/v1/models >/dev/null; then echo "gemma server already running"; exit 0; fi
mkdir -p "$ROOT/runs/logs"
HF_HUB_OFFLINE=1 nohup "$PY" -m mlx_vlm.server --host 127.0.0.1 --port 8095 --model "$MODEL" \
  >> "$ROOT/runs/logs/gemma.out" 2>&1 < /dev/null &
echo "starting gemma server ($MODEL) on 127.0.0.1:8095; log: runs/logs/gemma.out"
