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

STYLE = ("flat 2D cartoon illustration, thick clean dark-brown outlines, warm cream background, soft terracotta orange, "
         "mustard yellow and sage green accents, simple shapes, expressive funny face, modern editorial comic style, "
         "no text, no letters, no logos")

KEVIN = ("A cheerful young software developer named Kevin with messy brown hair, round face, big eyes, wearing a mustard "
         "yellow hoodie, sitting at a wooden desk in front of a computer monitor, a coffee mug on the desk, "
         "a small houseplant, side view three-quarter angle, full upper body visible. " + STYLE)

SCENES = {
    "s1": "Make him lean back relaxed with hands behind his head, smug happy grin, sunglasses pushed up on his head, "
          "the monitor glowing with colorful abstract code blocks, sparkles and little hearts floating around. Keep the "
          "same character, outfit, desk and style.",
    "s2": "An enormous avalanche of printed paper code sheets is pouring out of the monitor onto the desk and the floor, "
          "burying the keyboard; Kevin gives a careless thumbs up without looking at it. Keep the same character, "
          "outfit and style.",
    "s3": "Chaos: the monitor is on fire with big cartoon flames and black smoke, red warning triangles and broken "
          "bug creatures crawling out of the screen, Kevin panicking with hands on his cheeks, hair standing up, sweat "
          "drops flying, coffee spilled. Keep the same character, outfit and style.",
    "s4": "Kevin furiously yelling at the monitor with a huge open mouth, fists in the air, angry red face, steam coming "
          "out of his ears, comic action lines, a big empty speech bubble shape with no text. Keep the same character, "
          "outfit and style.",
    "s5": "Kevin collapsed face down on the desk, exhausted with spiral dizzy eyes, a little ghost floating up from his "
          "head, the monitor dark with a big empty battery icon, a sad empty glass jar of tokens tipped over. Keep the "
          "same character, outfit and style.",
    "s6": "Kevin calm, confident and happy, sitting upright, a friendly small floating orange eye-shaped robot mascot "
          "beside him pointing at the screen, the monitor shows big green check marks, a tidy desk, a soft golden glow. "
          "Keep the same character, outfit and style.",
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


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", default=[])
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    k = key()
    OUT.mkdir(parents=True, exist_ok=True)
    log_path = OUT / "prompts.json"
    log = json.loads(log_path.read_text()) if log_path.exists() else {}
    base = OUT / "kevin.jpg"
    if not base.exists() and (OUT / "kevin.webp").exists() and "kevin" not in a.only:
        sys.exit("kevin.jpg was converted to webp; regenerate it with --only kevin (new seed => new Kevin)")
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
    except Exception:  # noqa: BLE001
        pass


if __name__ == "__main__":
    main()
