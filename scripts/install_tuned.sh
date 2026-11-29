#!/usr/bin/env bash
# Install a trained distil SLM for offline use on an 8 GB Mac: download the LoRA adapter and convert it to MLX.
# No merge into full weights (that needs ~5 GB RAM for 2B, ~9 GB for 4B): the adapter is applied on top of the 4-bit base.
#   scripts/install_tuned.sh <slm-id> [name] [base]
#     name: folder name (default hindsight)   base: 2b (default), 4b, or sql (Qwen3.5-0.8B, the Ask-your-history model)
# Then serve it:  ADAPTER=models/<name>-adapter MODEL=models/base-mlx[-4b] scripts/serve_local.sh tuned
#
#   scripts/install_tuned.sh --release hindsight-4b|hindsight-2b|sql-0.8b
#     no distil labs account needed: downloads our published, already-converted adapter from the GitHub release
#     (SHA-256 pinned below) and fetches its pinned base model.
set -euo pipefail
cd "$(dirname "$0")/.."

base_for() {  # fetch the pinned base for 2b / 4b / sql into models/
  case "$1" in
    sql) base=models/base-mlx-0.8b; repo=mlx-community/Qwen3.5-0.8B-8bit; rev=87e768fbfa03994095f3d14527c80c5ae70c5758 ;;
    4b)  base=models/base-mlx-4b;   repo=mlx-community/Qwen3.5-4B-4bit;   rev=0e7ffd5c629ef7719d4cbc04069232580bfa9d9c ;;
    *)   base=models/base-mlx;      repo=mlx-community/Qwen3.5-2B-4bit;   rev=674aaa7240b91e8012fcad5d791b7dfe5ba90207 ;;
  esac
  [ -d "$base" ] || .venv/bin/python -c "from huggingface_hub import snapshot_download as s; s('$repo', local_dir='$base', revision='$rev')"
}

if [ "${1:-}" = "--release" ]; then
  name=${2:?usage: install_tuned.sh --release hindsight-4b|hindsight-2b|sql-0.8b}
  url="https://github.com/Fender2003/BigBerlinHack/releases/download/models-v1/$name-adapter-mlx.tar.gz"
  case "$name" in
    hindsight-4b) sum=bf4e5248935d1896917a2e28c367493d6c12f0d168a5419f360d298c84ccddd0; size=4b ;;
    hindsight-2b) sum=cf49e64a6a43506f94cd79e226d8221dada1ba8a2adf67e730631a795b360b78; size=2b ;;
    sql-0.8b)     sum=ad115a15bd2982adaa79919ec15e45b99ec89177698b2fd9c550cd4018f4e554; size=sql ;;
    *) echo "unknown model $name"; exit 2 ;;
  esac
  tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
  curl -fL --proto '=https' -o "$tmp/a.tgz" "$url"
  echo "$sum  $tmp/a.tgz" | shasum -a 256 -c -
  mkdir -p models && tar -xzf "$tmp/a.tgz" -C models
  base_for "$size"
  echo "ready: models/$name-adapter on $base (see LICENSE inside: distil labs R&D licence, non-commercial)"
  exit 0
fi

id=$1; name=${2:-hindsight}; size=${3:-2b}
dl=models/$name-download
mkdir -p "$dl"
distil slm download --destination "$dl" "$id"
(cd "$dl" && tar -xf model.tar)
base_for "$size"
.venv/bin/python scripts/peft_to_mlx.py "$dl/model-adapter" "models/$name-adapter"
echo "ready. serve with:  ADAPTER=models/$name-adapter MODEL=$base scripts/serve_local.sh tuned"
