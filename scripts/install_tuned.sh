#!/usr/bin/env bash
# Install a trained distil SLM for offline use on an 8 GB Mac: download the LoRA adapter and convert it to MLX.
# No merge into full weights (that needs ~5 GB RAM for 2B, ~9 GB for 4B): the adapter is applied on top of the 4-bit base.
#   scripts/install_tuned.sh <slm-id> [name] [base]
#     name: folder name (default hindsight)   base: 2b (default), 4b, or sql (Qwen3.5-0.8B, the Ask-your-history model)
# Then serve it:  ADAPTER=models/<name>-adapter MODEL=models/base-mlx[-4b] scripts/serve_local.sh tuned
set -euo pipefail
cd "$(dirname "$0")/.."
id=$1; name=${2:-hindsight}; size=${3:-2b}
dl=models/$name-download
mkdir -p "$dl"
distil slm download --destination "$dl" "$id"
(cd "$dl" && tar -xf model.tar)
if [ "$size" = sql ]; then
  base=models/base-mlx-0.8b   # 8-bit: a 0.8B loses too much at 4-bit; still ~1 GB
  [ -d "$base" ] || .venv/bin/python -c "from huggingface_hub import snapshot_download as s; s('mlx-community/Qwen3.5-0.8B-8bit', local_dir='$base', revision='87e768fbfa03994095f3d14527c80c5ae70c5758')"
elif [ "$size" = 4b ]; then
  base=models/base-mlx-4b
  [ -d "$base" ] || .venv/bin/python -c "from huggingface_hub import snapshot_download as s; s('mlx-community/Qwen3.5-4B-4bit', local_dir='$base', revision='0e7ffd5c629ef7719d4cbc04069232580bfa9d9c')"
else
  base=models/base-mlx
  [ -d "$base" ] || .venv/bin/python -c "from huggingface_hub import snapshot_download as s; s('mlx-community/Qwen3.5-2B-4bit', local_dir='$base', revision='674aaa7240b91e8012fcad5d791b7dfe5ba90207')"
fi
.venv/bin/python scripts/peft_to_mlx.py "$dl/model-adapter" "models/$name-adapter"
echo "ready. serve with:  ADAPTER=models/$name-adapter MODEL=$base scripts/serve_local.sh tuned"
