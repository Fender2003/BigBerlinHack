#!/usr/bin/env bash
# Review project-days with DeepSeek on Nebius instead of the local model (ONLINE: sends redacted day summaries).
# For testing the dashboard / extension flow before the fine-tuned model is installed.
#   scripts/review_nebius.sh                      -> latest project-day
#   scripts/review_nebius.sh --last 3             -> 3 most recent project-days
#   scripts/review_nebius.sh --project freesearch -> one project's latest day
set -euo pipefail
cd "$(dirname "$0")/.."
key=$(grep '^NEBIUS_API_KEY=' .env | cut -d= -f2-)
HINDSIGHT_LOCAL_BASE_URL=https://api.tokenfactory.nebius.com/v1 \
HINDSIGHT_LOCAL_MODEL=deepseek-ai/DeepSeek-V4-Pro-0813 \
HINDSIGHT_LOCAL_API_KEY="$key" HINDSIGHT_LOCAL_MAX_TOKENS=8000 \
  exec .venv/bin/hindsight review "$@"
