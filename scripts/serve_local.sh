#!/usr/bin/env bash
# Serve the base and/or fine-tuned student locally with MLX (OpenAI-compatible API, no internet needed once downloaded).
#   scripts/serve_local.sh base    -> models/base-mlx       on 127.0.0.1:8081
#   scripts/serve_local.sh tuned   -> models/hindsight-mlx  on 127.0.0.1:8080
# Thinking is disabled: distil trains the student with enable_thinking=false, and the base gets the same treatment.
set -euo pipefail
cd "$(dirname "$0")/.."
which=${1:-tuned}
if [ "$which" = base ]; then path=models/base-mlx; port=8081; else path=${MODEL:-models/hindsight-mlx}; port=${PORT:-8080}; fi
exec .venv/bin/mlx_lm.server --model "$path" --host 127.0.0.1 --port "$port" --max-tokens 1500 --temp 0 \
  --chat-template-args '{"enable_thinking":false}'
