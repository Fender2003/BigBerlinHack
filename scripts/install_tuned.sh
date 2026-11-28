#!/usr/bin/env bash
# Download a trained distil SLM, merge its LoRA adapter, convert to 4-bit MLX for local serving.
#   scripts/install_tuned.sh <slm-id> [name]      -> models/<name>-mlx  (default name: hindsight)
set -euo pipefail
cd "$(dirname "$0")/.."
id=$1; name=${2:-hindsight}
dl=models/$name-download
mkdir -p "$dl"
distil slm download --destination "$dl" "$id"
(cd "$dl" && tar -xf model.tar)
base=models/qwen3.5-2b-hf
[ -d "$base" ] || base=Qwen/Qwen3.5-2B
.venv/bin/python scripts/merge_adapter.py --base "$base" --adapter "$dl/model-adapter" --out "models/$name-merged"
rm -rf "models/$name-mlx"
.venv/bin/mlx_lm.convert --hf-path "models/$name-merged" --mlx-path "models/$name-mlx" -q
rm -rf "models/$name-merged"   # keep disk free; the adapter stays in $dl
echo "ready: models/$name-mlx  (serve with: scripts/serve_local.sh tuned, or MODEL=models/$name-mlx)"
