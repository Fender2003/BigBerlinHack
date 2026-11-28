"""Merge the distil labs LoRA adapter into its base model so it can run on a Mac with MLX (or llama.cpp).

distil labs ships `model-adapter/` (LoRA) and documents vLLM serving, which does not run on Apple Silicon.
This merges the adapter into full weights, then you convert + serve with MLX:

    uv pip install torch transformers peft mlx-lm
    python scripts/merge_adapter.py --base Qwen/Qwen3.5-2B --adapter models/hindsight/model-adapter --out models/hindsight-merged
    mlx_lm.convert --hf-path models/hindsight-merged --mlx-path models/hindsight-mlx -q
    mlx_lm.server --model models/hindsight-mlx --port 8080

The base model for the "before" comparison is served the same way from the un-merged base:
    mlx_lm.convert --hf-path Qwen/Qwen3.5-2B --mlx-path models/base-mlx -q
    mlx_lm.server --model models/base-mlx --port 8081
"""
import argparse


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--adapter", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    model = AutoModelForCausalLM.from_pretrained(a.base, torch_dtype=torch.bfloat16)
    model = PeftModel.from_pretrained(model, a.adapter).merge_and_unload()
    model.save_pretrained(a.out)
    AutoTokenizer.from_pretrained(a.base).save_pretrained(a.out)
    print(f"merged model -> {a.out}")


if __name__ == "__main__":
    main()
