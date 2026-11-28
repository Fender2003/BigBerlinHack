"""Convert the distil labs LoRA adapter (PEFT format) into an MLX adapter for the 4-bit MLX base model.

This avoids merging into full bf16 weights (which needs ~5 GB RAM for 2B and ~9 GB for 4B): the adapter is applied on
top of the quantized base at load time, so serving a fine-tuned 2B needs ~2 GB RAM and a 4B ~3 GB, on an 8 GB Mac.

    python scripts/peft_to_mlx.py models/hindsight-download/model-adapter models/hindsight-adapter
    mlx_lm.server --model models/base-mlx --adapter-path models/hindsight-adapter --port 8080
    (or: MODEL=models/base-mlx ADAPTER=models/hindsight-adapter scripts/serve_local.sh tuned)

PEFT computes y = W x + (alpha / r) * B (A x), with A: [r, in] and B: [out, r].
mlx_lm's LoRALinear computes y = W x + scale * (x @ lora_a) @ lora_b, so lora_a = A.T, lora_b = B.T, scale = alpha / r.
"""
import argparse
import json
import re
from pathlib import Path

PEFT_KEY = re.compile(r"^base_model\.model\.model\.language_model\.layers\.(\d+)\.(.+)\.lora_([AB])\.weight$")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("adapter", help="distil model-adapter/ folder (adapter_config.json + adapter_model.safetensors)")
    ap.add_argument("out", help="output folder for the MLX adapter")
    a = ap.parse_args()

    import mlx.core as mx
    from safetensors.numpy import load_file

    src = Path(a.adapter)
    cfg = json.loads((src / "adapter_config.json").read_text())
    if cfg.get("use_dora") or cfg.get("use_rslora"):
        raise SystemExit("DoRA / rsLoRA adapters are not supported by this converter")
    r, alpha = int(cfg["r"]), float(cfg.get("lora_alpha", cfg["r"]))
    weights, keys, layers = {}, set(), set()
    for name, arr in load_file(str(src / "adapter_model.safetensors")).items():
        m = PEFT_KEY.match(name)
        if not m:
            raise SystemExit(f"unexpected adapter tensor: {name}")
        layer, module, ab = m.groups()
        layers.add(int(layer))
        keys.add(module)
        target = f"language_model.model.layers.{layer}.{module}.lora_{'a' if ab == 'A' else 'b'}"
        weights[target] = mx.array(arr.T.astype("float32")).astype(mx.float16)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    mx.save_safetensors(str(out / "adapters.safetensors"), weights)
    config = {"fine_tune_type": "lora", "num_layers": max(layers) + 1,
              "lora_parameters": {"rank": r, "scale": alpha / r, "dropout": 0.0, "keys": sorted(keys)}}
    (out / "adapter_config.json").write_text(json.dumps(config, indent=2))
    print(f"MLX adapter -> {out}  ({len(weights) // 2} LoRA modules over {len(layers)} layers, rank {r}, scale {alpha / r})")


if __name__ == "__main__":
    main()
