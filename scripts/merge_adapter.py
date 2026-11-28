"""Merge the distil labs LoRA adapter into its base model so it can run on a Mac with MLX (or llama.cpp).

distil labs ships `model-adapter/` (LoRA) and documents vLLM serving, which does not run on Apple Silicon.
This merges the adapter into full weights, then you convert + serve with MLX:

    uv pip install torch transformers peft mlx-lm
    python scripts/merge_adapter.py --base Qwen/Qwen3.5-2B --adapter models/hindsight/model-adapter --out models/hindsight-merged
    mlx_lm.convert --hf-path models/hindsight-merged --mlx-path models/hindsight-mlx -q
    scripts/serve_local.sh tuned       # 127.0.0.1:8080

The base for the "before" numbers is mlx-community/Qwen3.5-2B-4bit (same 4-bit MLX quantization):
    scripts/serve_local.sh base        # 127.0.0.1:8081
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
    from transformers import AutoConfig, AutoModelForCausalLM, AutoProcessor, AutoTokenizer

    # Qwen3.5 small models are vision-language (Qwen3_5ForConditionalGeneration): load them with the
    # image-text class so the saved checkpoint keeps the layout mlx_lm.convert expects.
    arch = (AutoConfig.from_pretrained(a.base).architectures or [""])[0]
    if "ConditionalGeneration" in arch:
        from transformers import AutoModelForImageTextToText as Auto
    else:
        Auto = AutoModelForCausalLM
    model = Auto.from_pretrained(a.base, torch_dtype=torch.bfloat16)
    model = PeftModel.from_pretrained(model, a.adapter).merge_and_unload()
    model.save_pretrained(a.out)
    AutoTokenizer.from_pretrained(a.base).save_pretrained(a.out)
    try:
        AutoProcessor.from_pretrained(a.base).save_pretrained(a.out)
    except Exception:  # noqa: BLE001 - text-only bases have no processor
        pass
    print(f"merged model -> {a.out}")


if __name__ == "__main__":
    main()
