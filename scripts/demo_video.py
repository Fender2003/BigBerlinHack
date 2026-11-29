"""Put the demo together from separately recorded video clips and voice lines (video first, audio after).

    demo/clips/01-problem.mov  02-idea.mov  ...   silent screen recordings, one per scene (any size / fps)
    demo/voice/01-problem.m4a  02-idea.m4a ...    one voice line per scene, recorded while watching its clip

    .venv/bin/python scripts/demo_video.py times   # how long each clip is -> how long each voice line may be
    .venv/bin/python scripts/demo_video.py build   # pair, align, join -> demo/hindsight-demo.mp4

Pairing is by the number prefix. Per scene: the clip is scaled to 1920x1080 / 30 fps; if the voice is longer than the
clip, the clip's last frame is held until the voice ends; if the clip is longer, the rest plays under silence (or use
--fit to speed the clip up to the voice length, max 2x). A scene with no voice file plays silently. Audio is
loudness-normalised (EBU R128, -16 LUFS). Needs ffmpeg + ffprobe.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess  # nosec B404 - fixed argv to ffmpeg/ffprobe, no shell
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo"
VIDEO_EXT = {".mov", ".mp4", ".m4v", ".mkv", ".webm"}
AUDIO_EXT = {".m4a", ".wav", ".mp3", ".aac", ".caf", ".aiff", ".flac", ".ogg"}

FF = shutil.which("ffmpeg") or "ffmpeg"
FP = shutil.which("ffprobe") or "ffprobe"


def duration(path: Path) -> float:
    out = subprocess.run([FP, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],  # nosec B603
                         capture_output=True, text=True, check=True).stdout
    return float(json.loads(out)["format"]["duration"])


def scenes() -> list[tuple[str, Path, Path | None]]:
    clips = {m.group(1): p for p in sorted((DEMO / "clips").glob("*")) if p.suffix.lower() in VIDEO_EXT
             and (m := re.match(r"(\d+)", p.name))}
    voice = {m.group(1): p for p in sorted((DEMO / "voice").glob("*")) if p.suffix.lower() in AUDIO_EXT
             and (m := re.match(r"(\d+)", p.name))} if (DEMO / "voice").exists() else {}
    if not clips:
        sys.exit(f"no clips in {DEMO / 'clips'} (name them 01-….mov, 02-….mov, …)")
    return [(k, clips[k], voice.get(k)) for k in sorted(clips, key=int)]


def cmd_times(_a) -> None:
    total = 0.0
    print(f"{'scene':<28} {'clip':>7} {'voice':>7}")
    for k, clip, voice in scenes():
        c = duration(clip); total += c
        v = f"{duration(voice):6.1f}s" if voice else "   –   "
        print(f"{clip.name:<28} {c:6.1f}s {v}")
    print(f"{'total video':<28} {total:6.1f}s  ({int(total // 60)}:{int(total % 60):02d})")


def cmd_build(a) -> None:
    tmp = Path(tempfile.mkdtemp(prefix="hs-demo-"))
    parts, total = [], 0.0
    for k, clip, voice in scenes():
        c = duration(clip)
        v = duration(voice) if voice else 0.0
        out = tmp / f"{k}.mp4"
        vf = "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0xfdf6ec,fps=30,format=yuv420p"
        length = c
        if voice and v > c:
            if a.fit and c / v >= 0.5:
                vf += f",setpts={v / c:.4f}*PTS"         # slow the clip down a little to match the voice
            else:
                vf += f",tpad=stop_mode=clone:stop_duration={v - c + 0.3:.2f}"
            length = v + 0.3
        elif voice and a.fit and c > v + 0.5 and c / v <= 2:
            vf += f",setpts={(v + 0.3) / c:.4f}*PTS"     # speed the clip up to the voice (max 2x)
            length = v + 0.3
        cmd = [FF, "-y", "-loglevel", "error", "-i", str(clip)]
        if voice:
            cmd += ["-i", str(voice), "-filter_complex",
                    f"[0:v]{vf}[v];[1:a]loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,apad[a]",
                    "-map", "[v]", "-map", "[a]"]
        else:
            cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-filter_complex", f"[0:v]{vf}[v]",
                    "-map", "[v]", "-map", "1:a"]
        cmd += ["-t", f"{length:.2f}", "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-c:a", "aac", "-b:a", "160k",
                "-ac", "2", "-ar", "48000", str(out)]
        subprocess.run(cmd, check=True)  # nosec B603
        parts.append(out); total += length
        print(f"{clip.name:<28} clip {c:5.1f}s  voice {v:5.1f}s  ->  {length:5.1f}s")
    lst = tmp / "list.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in parts))
    final = DEMO / a.out
    subprocess.run([FF, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",  # nosec B603
                    "-movflags", "+faststart", str(final)], check=True)
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n-> {final}  ({int(total // 60)}:{int(total % 60):02d})")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("times").set_defaults(fn=cmd_times)
    b = sub.add_parser("build")
    b.add_argument("--fit", action="store_true", help="speed clips up / slow them down (max 2x) to match each voice line")
    b.add_argument("--out", default="hindsight-demo.mp4")
    b.set_defaults(fn=cmd_build)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
