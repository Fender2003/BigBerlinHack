"""The demo's closing shot: Kevin the potato (landing page mascot) struggling to carry a big THANK YOU plate.

    .venv/bin/python scripts/gen_thankyou.py            # -> demo/thankyou-still.jpg + demo/thankyou.mp4
    .venv/bin/python scripts/gen_thankyou.py --video-only

1. FLUX.1 Kontext [pro] edits landing/art/kevin.webp (same character and flat sticker style) into the still.
2. FLUX 3 video (image-to-video, 5 s, HD, no audio) animates it. Needs BLACKFORESTLAB_API in .env and Pillow.
Cost: ~$0.04 for the still + ~$0.75 for 5 s of HD video.
"""
from __future__ import annotations

import argparse
import base64
import io
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "demo"
API = "https://api.bfl.ai/v1"

STILL = ("Kevin the potato mascot is now standing and holding a huge round serving plate above his head with both tiny "
         "stick arms, struggling: knees wobbling, googly eyes straining, sweat drops flying, tongue sticking out. The "
         "plate is much bigger than him and has the words THANK YOU written on it in bold dark-brown letters. Same "
         "mascot, same flat vector sticker style with bold outlines, plain cream background, no desk, no laptop.")
MOTION = ("The little potato wobbles under the heavy THANK YOU plate, staggers a step left and right, nearly drops it, "
          "then steadies and lifts it up proudly with a big grin. Simple flat 2D cartoon animation, static camera, "
          "plain cream background, the text on the plate stays readable.")


def key() -> str:
    for line in (ROOT / ".env").read_text().splitlines():
        if line.startswith("BLACKFORESTLAB_API="):
            return line.split("=", 1)[1].strip().strip("\"'")
    sys.exit("BLACKFORESTLAB_API missing in .env")


def run(endpoint: str, body: dict, k: str, every: float = 2.0, tries: int = 300) -> str:
    h = {"x-key": k, "accept": "application/json", "Content-Type": "application/json"}
    r = httpx.post(f"{API}/{endpoint}", json=body, headers=h, timeout=60)
    if r.status_code >= 400:
        sys.exit(f"{endpoint}: HTTP {r.status_code} {r.text[:300]}")
    poll = r.json()["polling_url"]
    for _ in range(tries):
        time.sleep(every)
        p = httpx.get(poll, headers=h, timeout=30).json()
        if p.get("status") == "Ready":
            return p["result"]["sample"]
        if p.get("status") in ("Error", "Failed", "Content Moderated", "Request Moderated"):
            sys.exit(f"{endpoint}: {p.get('status')} {str(p)[:300]}")
    sys.exit(f"{endpoint}: timed out")


def b64_jpeg(path: Path) -> str:
    from PIL import Image  # noqa: PLC0415
    buf = io.BytesIO()
    Image.open(path).convert("RGB").save(buf, "JPEG", quality=92)
    return base64.b64encode(buf.getvalue()).decode()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--video-only", action="store_true")
    ap.add_argument("--seconds", type=int, default=5)
    a = ap.parse_args()
    k = key()
    OUT.mkdir(exist_ok=True)
    still = OUT / "thankyou-still.jpg"
    if not a.video_only or not still.exists():
        url = run("flux-kontext-pro", {"prompt": STILL, "input_image": b64_jpeg(ROOT / "landing" / "art" / "kevin.webp"),
                                       "aspect_ratio": "16:9", "output_format": "jpeg", "seed": 11}, k)
        still.write_bytes(httpx.get(url, timeout=60).content)
        print("still ->", still)
    url = run("flux-3-video", {"mode": "i2v", "prompt": MOTION, "keyframes": b64_jpeg(still),
                               "duration": a.seconds, "resolution": "hd", "aspect_ratio": "16:9",
                               "generate_audio": False}, k, every=4.0)
    (OUT / "thankyou.mp4").write_bytes(httpx.get(url, timeout=120).content)
    print("video ->", OUT / "thankyou.mp4")
    print("credits left:", httpx.get(f"{API}/credits", headers={"x-key": k}, timeout=20).json().get("credits"))


if __name__ == "__main__":
    main()
