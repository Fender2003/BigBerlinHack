#!/usr/bin/env bash
# Serve the base and/or fine-tuned student locally with MLX (OpenAI-compatible API, no internet needed once downloaded).
#   scripts/serve_local.sh base    -> models/base-mlx       on 127.0.0.1:8081
#   scripts/serve_local.sh tuned   -> models/hindsight-mlx  on 127.0.0.1:8080
# Thinking is disabled: distil trains the student with enable_thinking=false, and the base gets the same treatment.
set -euo pipefail
cd "$(dirname "$0")/.."
which=${1:-tuned}
# Fine-tuned without merging (8 GB Macs): ADAPTER=models/hindsight-adapter applies the converted LoRA (scripts/peft_to_mlx.py)
# on top of the 4-bit base at load time.
if [ "$which" = base ]; then path=${MODEL:-models/base-mlx}; port=8081; else path=${MODEL:-models/hindsight-mlx}; port=${PORT:-8080}; fi
extra=()
if [ "$which" != base ] && [ -n "${ADAPTER:-}" ]; then path=${MODEL:-models/base-mlx}; extra=(--adapter-path "$ADAPTER"); fi
exec .venv/bin/mlx_lm.server --model "$path" ${extra[@]+"${extra[@]}"} --host 127.0.0.1 --port "$port" --max-tokens 1500 --temp 0 \
  --prompt-cache-size 1 --kv-bits 8 \
  --chat-template-args '{"enable_thinking":false}'
