"""Cut the raw OpenScreen recordings into the 8 demo scenes (silent), with speed-ups and slow eased zooms.

    .venv/bin/python scripts/edit_demo.py            # -> demo/clips/01-problem.mp4 … 08-close.mp4 + demo/draft-silent.mp4
    .venv/bin/python scripts/edit_demo.py --only 5   # one scene
    .venv/bin/python scripts/edit_demo.py --edl scripts/demo_edl.json --out demo/hindsight-cut.mp4   # one cut video

Then record the voice lines (demo/voice/0N-*.m4a) and run scripts/demo_video.py build.
EDL format per scene: list of segments (recording id or file name, start s, end s, speed, [zooms], keep_audio?); a zoom
is (start s, end s, scale, focus x 0-1, focus y 0-1) in the segment's OUTPUT time (after the speed change). Every
segment gets an audio track (the recording's own when keep_audio is true, else silence) so scenes join cleanly.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess  # nosec B404 - fixed argv to ffmpeg
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REC = Path.home() / "Library" / "Application Support" / "openscreen" / "recordings"
OUT = ROOT / "demo" / "clips"
FF = shutil.which("ffmpeg") or "ffmpeg"
W, H, FPS = 1920, 1080, 30

EDL = {
    "01-problem": [("CARD", 0, 18, 1, [])],                                   # replace with your face-cam clip
    "02-idea": [("1795940228725", 0.0, 18.6, 1.3, [(7.6, 12.5, 1.6, 0.30, 0.32)])],
    "03-what": [("1795940346508", 0.0, 16.0, 1.0, [(0.4, 3.6, 1.7, 0.45, 0.40),     # why this score
                                                     (5.0, 9.0, 1.6, 0.45, 0.62),     # performance calendar
                                                     (10.6, 15.6, 1.7, 0.86, 0.45)])],  # day report: principle + quote
    "04-models": [("1795940489417", 0.0, 19.2, 1.25, [(3.5, 7.5, 1.8, 0.33, 0.62),      # distil 3.6% -> 71.4%
                                                        (10.0, 14.5, 1.5, 0.35, 0.55)])],  # bars
    "05-local": [("1795940593566", 1.0, 9.0, 1.0, [(2.5, 7.5, 1.8, 0.70, 0.86)]),        # No secrets nudge
                 ("1795940593566", 15.0, 19.5, 1.0, [(0.5, 4.5, 1.8, 0.80, 0.22)]),      # [Reviewer] on 127.0.0.1
                 ("1795940593566", 19.5, 43.5, 8.0, []),                                  # the wait, 8x
                 ("1795940593566", 43.5, 48.0, 1.0, [(0.3, 4.5, 1.8, 0.14, 0.30)])],     # score 80 -> 73
    "06-ask": [("1795940996128", 0.0, 16.1, 1.0, [(4.5, 10.5, 1.8, 0.86, 0.80),          # question + answer + badge
                                                   (12.0, 16.0, 1.6, 0.62, 0.32)])],     # SQL model calls in terminal
    "07-agent": [("1795941333763", 0.5, 19.9, 1.6, [(2.5, 11.5, 1.6, 0.50, 0.30)]),     # hindsight_check -> runs tests
                 ("1795941397044", 0.0, 7.0, 1.2, [(0.5, 5.5, 1.6, 0.40, 0.45)]),        # agent rules -> CLAUDE.md
                 ("1795941446649", 0.2, 3.6, 1.0, [(0.3, 3.4, 1.5, 0.40, 0.35)]),        # Aikido (page reloads 4-5 s: skipped)
                 ("1795941446649", 5.4, 7.2, 1.0, [])],
    "08-close": [("1795940106829", 0.0, 25.8, 3.2, [])],                                  # landing page, sped up
}
RAMP = 0.6  # seconds to ease in / out of a zoom


def zoom_expr(zooms) -> tuple[str, str, str]:
    """zoompan z / x / y expressions: eased zoom windows on output time `it`."""
    if not zooms:
        return "1", "0", "0"
    parts, fx, fy = [], "0.5", "0.5"
    for a, b, s, cx, cy in zooms:
        e = f"min(clip((it-{a})/{RAMP},0,1),clip(({b}-it)/{RAMP},0,1))"
        parts.append(f"({s - 1:.3f}*({e})*({e})*(3-2*({e})))")
        fx = f"if(between(it,{a - RAMP},{b + RAMP}),{cx},{fx})"
        fy = f"if(between(it,{a - RAMP},{b + RAMP}),{cy},{fy})"
    z = "1+" + "+".join(parts)
    x = f"clip(({fx})*iw-iw/zoom/2,0,iw-iw/zoom)"
    y = f"clip(({fy})*ih-ih/zoom/2,0,ih-ih/zoom)"
    return z, x, y


def card(path: Path, seconds: float, text: str) -> None:
    """A plain placeholder card (no drawtext in this ffmpeg): rendered with Pillow if available, else plain colour."""
    png = path.with_suffix(".png")
    try:
        from PIL import Image, ImageDraw, ImageFont  # noqa: PLC0415
        im = Image.new("RGB", (W, H), "#fdf6ec"); d = ImageDraw.Draw(im)
        f = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 64)
        d.text((W / 2, H / 2), text, fill="#2b2522", font=f, anchor="mm"); im.save(png)
        src = ["-loop", "1", "-i", str(png)]
    except Exception:  # noqa: BLE001
        src = ["-f", "lavfi", "-i", f"color=c=0xfdf6ec:s={W}x{H}"]
    subprocess.run([FF, "-y", "-loglevel", "error", *src, "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",  # nosec B603
                    "-t", str(seconds), "-r", str(FPS), "-pix_fmt", "yuv420p", "-map", "0:v", "-map", "1:a",
                    "-c:v", "libx264", "-crf", "18", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
                    str(path)], check=True)
    png.unlink(missing_ok=True)


def source(src: str) -> Path:
    return REC / (src if "." in src else f"recording-{src}.mp4")


def atempo(speed: float) -> str:
    """atempo accepts 0.5-2.0 per stage: chain stages for bigger speed-ups."""
    out, left = [], speed
    while left > 2.0:
        out.append("atempo=2.0"); left /= 2.0
    out.append(f"atempo={left:.4f}")
    return ",".join(out)


def segment(src: str, a: float, b: float, speed: float, zooms, out: Path, keep_audio: bool = False) -> None:
    z, x, y = zoom_expr(zooms)
    vf = (f"setpts=(PTS-STARTPTS)/{speed},fps={FPS},scale={W * 2}:{H * 2}:flags=lanczos,"
          f"zoompan=z='{z}':x='{x}':y='{y}':d=1:s={W}x{H}:fps={FPS},format=yuv420p")
    length = (b - a) / speed
    if keep_audio:
        audio = ["-filter_complex", f"[0:v]{vf}[v];[0:a]asetpts=PTS-STARTPTS,{atempo(speed)},aresample=48000,"
                 f"loudnorm=I=-16:TP=-1.5:LRA=11,apad[a]", "-map", "[v]", "-map", "[a]"]
        inputs = ["-ss", f"{a}", "-to", f"{b}", "-i", str(source(src))]
    else:
        audio = ["-filter_complex", f"[0:v]{vf}[v]", "-map", "[v]", "-map", "1:a"]
        inputs = ["-ss", f"{a}", "-to", f"{b}", "-i", str(source(src)), "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
    subprocess.run([FF, "-y", "-loglevel", "error", *inputs, *audio, "-t", f"{length:.3f}",  # nosec B603
                    "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                    "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2", str(out)], check=True)


def build_scene(name: str, segs, tmp: Path) -> Path:
    parts = []
    for i, seg in enumerate(segs):
        src, a, b, speed, zooms = seg[:5]
        p = tmp / f"{name}-{i}.mp4"
        if src == "CARD":
            card(p, b - a, "[ face cam: the problem ]")
        else:
            segment(src, a, b, speed, zooms, p, keep_audio=bool(seg[5]) if len(seg) > 5 else False)
        parts.append(p)
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"{name}.mp4"
    lst = tmp / f"{name}.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in parts))
    subprocess.run([FF, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out)],  # nosec B603
                   check=True)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", default=[])
    ap.add_argument("--edl", help="JSON edit list {scene: [[src, start, end, speed, [[z0, z1, scale, cx, cy]], keep_audio]]}")
    ap.add_argument("--out", default="demo/draft-silent.mp4")
    ap.add_argument("--scenes", default="demo/clips", help="folder for the per-scene files")
    a = ap.parse_args()
    global OUT
    OUT = ROOT / a.scenes
    edl = json.loads(Path(a.edl).read_text()) if a.edl else EDL
    tmp = Path(tempfile.mkdtemp(prefix="hs-edit-"))
    outs = []
    for name, segs in edl.items():
        if a.only and not any(name.startswith(o.zfill(2)) for o in a.only):
            outs.append(OUT / f"{name}.mp4"); continue
        print("building", name, flush=True)
        outs.append(build_scene(name, segs, tmp))
    lst = tmp / "all.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in outs if p.exists()))
    draft = ROOT / a.out
    subprocess.run([FF, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(draft)],  # nosec B603
                   check=True)
    shutil.rmtree(tmp, ignore_errors=True)
    print("->", draft)


if __name__ == "__main__":
    main()
