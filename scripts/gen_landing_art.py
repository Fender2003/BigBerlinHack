"""Generate the landing page's cartoon panels with Black Forest Labs (FLUX), reproducibly.

    .venv/bin/python scripts/gen_landing_art.py [--only s3] [--seed 7]

1. `kevin` (FLUX 1.1 [pro], text-to-image) defines the character.
2. Every scene is a FLUX.1 Kontext [pro] edit of that image, so Kevin stays the same person across panels.
Outputs landing/art/<name>.jpg (+ prompts.json with prompts, seeds and model per image); the page uses WebP copies
(1100 px, quality 80), made with Pillow: `uv run --with pillow python -c "..."` (see git history). Needs BLACKFORESTLAB_API in
.env. Cost: ~$0.04 per image (about $0.30 for the full set).
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "landing" / "art"
API = "https://api.bfl.ai/v1"

STYLE = ("flat vector sticker illustration, bold uniform black outlines of equal width, only flat fills in mustard "
         "yellow, terracotta orange, sage green, cream and black, no gradients, no shading, no texture, no 3D, "
         "plain solid cream background, minimal props, funny mascot character design, no text, no letters, no logos")

KEVIN = ("Kevin, a chubby round potato-shaped blob mascot, mustard yellow body, enormous googly eyes, tiny stick arms "
         "and legs, a single green sprout growing from the top of his head, oversized headphones, sitting on a tiny "
         "office chair in front of a small laptop on a tiny desk, cheeky grin. " + STYLE)

SCENES = {
    "s1": "Kevin leans back on the tiny chair with his stick arms behind his head, smug grin, tiny sunglasses on his "
          "googly eyes, little hearts and sparkles floating up from the laptop. Same mascot, same flat sticker style, "
          "plain cream background.",
    "s2": "A ridiculous avalanche of paper sheets pours out of the laptop and buries the desk and half of Kevin; only "
          "his eyes, sprout and one stick arm giving a thumbs up stick out. Same mascot, same flat sticker style.",
    "s3": "PANIC: Kevin is terrified, mouth wide open in a scream, googly eyes huge and popping, both stick hands "
          "on his cheeks, sprout standing straight up, sweat drops flying off him; the laptop in front of him is on "
          "fire with big flat flames and little bug creatures fleeing. Same mascot, same flat sticker style.",
    "s4": "Kevin furious and bright red, steam puffs from his ears, stick fists in the air, yelling at the laptop with a "
          "huge open mouth, comic action lines. Same mascot, same flat sticker style, no text.",
    "s5": "Kevin collapsed face down on the desk, completely exhausted, X-shaped eyes, sprout wilted and drooping, a "
          "small translucent ghost of Kevin floating up above him; the laptop screen shows a big EMPTY battery icon "
          "outlined in red with nothing inside. Same mascot, same flat sticker style, no food.",
    "s6": "Kevin sitting upright, calm and proud, a tiny golden halo above his sprout, the laptop shows big green check "
          "marks, a small friendly orange eye-shaped robot buddy giving him a high five. Same mascot, same flat "
          "sticker style.",
}


def key() -> str:
    for line in (ROOT / ".env").read_text().splitlines():
        if line.startswith("BLACKFORESTLAB_API="):
            return line.split("=", 1)[1].strip().strip("\"'")
    sys.exit("BLACKFORESTLAB_API missing in .env")


def run(endpoint: str, body: dict, k: str) -> bytes:
    h = {"x-key": k, "accept": "application/json", "Content-Type": "application/json"}
    r = httpx.post(f"{API}/{endpoint}", json=body, headers=h, timeout=60)
    r.raise_for_status()
    poll = r.json()["polling_url"]
    for _ in range(180):
        time.sleep(1.5)
        p = httpx.get(poll, headers=h, timeout=30).json()
        if p.get("status") == "Ready":
            return httpx.get(p["result"]["sample"], timeout=60).content
        if p.get("status") in ("Error", "Failed", "Content Moderated", "Request Moderated"):
            raise RuntimeError(f"{endpoint}: {p.get('status')} {str(p)[:200]}")
    raise TimeoutError(endpoint)


def candidates(k: str, seeds) -> None:
    """A few base mascots to choose from: landing/art/candidate-<seed>.jpg"""
    OUT.mkdir(parents=True, exist_ok=True)
    for sd in seeds:
        img = run("flux-pro-1.1", {"prompt": KEVIN, "width": 1216, "height": 896, "seed": sd, "output_format": "jpeg"}, k)
        (OUT / f"candidate-{sd}.jpg").write_bytes(img)
        print(f"candidate-{sd}.jpg")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", default=[])
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--candidates", type=int, nargs="*", help="seeds: only generate base mascot candidates")
    a = ap.parse_args()
    k = key()
    if a.candidates:
        return candidates(k, a.candidates)
    OUT.mkdir(parents=True, exist_ok=True)
    log_path = OUT / "prompts.json"
    log = json.loads(log_path.read_text()) if log_path.exists() else {}
    base = OUT / "kevin.jpg"
    if not base.exists() or "kevin" in a.only:
        img = run("flux-pro-1.1", {"prompt": KEVIN, "width": 1216, "height": 896, "seed": a.seed, "output_format": "jpeg",
                                    "prompt_upsampling": False}, k)
        base.write_bytes(img)
        log["kevin"] = {"model": "flux-pro-1.1", "seed": a.seed, "prompt": KEVIN}
        print("kevin.jpg", len(img))
    ref = base64.b64encode(base.read_bytes()).decode()
    for name, prompt in SCENES.items():
        if a.only and name not in a.only:
            continue
        img = run("flux-kontext-pro", {"prompt": prompt, "input_image": ref, "seed": a.seed, "aspect_ratio": "4:3",
                                        "output_format": "jpeg"}, k)
        (OUT / f"{name}.jpg").write_bytes(img)
        log[name] = {"model": "flux-kontext-pro", "seed": a.seed, "prompt": prompt, "reference": "kevin.jpg"}
        print(f"{name}.jpg", len(img))
    log_path.write_text(json.dumps(log, indent=1))
    try:
        c = httpx.get(f"{API}/credits", headers={"x-key": k}, timeout=20).json()
        print("credits left:", c.get("credits"))
    except httpx.HTTPError as exc:  # the balance is only informational
        print("credits: unavailable", exc.__class__.__name__)


if __name__ == "__main__":
    main()
