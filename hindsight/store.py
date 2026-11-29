"""Local review store: every review the local model produces is appended to data/reviews.jsonl.

The dashboard and the VS Code extension read from here, so viewing past days never needs the model or internet.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import safe_io
from .schema import DIMENSIONS

ROOT = Path(__file__).resolve().parent.parent
REVIEWS = ROOT / "data" / "reviews.jsonl"
LABELED = ROOT / "data" / "labeled.jsonl"
RUNS = ROOT / "runs"
SETTINGS = ROOT / "data" / "settings.json"


def load_settings(path: Path = SETTINGS) -> Dict[str, Any]:
    try:
        data = json.loads(safe_io.read_text(path))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(update: Dict[str, Any], path: Path = SETTINGS) -> Dict[str, Any]:
    data = load_settings(path)
    if "projects" in update:
        names = update["projects"]
        if not isinstance(names, list) or not all(isinstance(n, str) and 0 < len(n) <= 200 for n in names) or len(names) > 500:
            raise ValueError("projects must be a list of names")
        data["projects"] = names
    if "model" in update:
        if update["model"] not in ("2b", "4b"):
            raise ValueError("model must be 2b or 4b")
        data["model"] = update["model"]
    safe_io.write_text(path, json.dumps(data, indent=1))
    return data


STAT_RE = re.compile(r"(chats|turns|lines changed|test runs|failed commands): (\d+)")


def day_stats(packet: str) -> Dict[str, int]:
    """Counts from the packet's PROJECT line: chats, turns, lines_changed, test_runs, failed_commands."""
    line = next((ln for ln in packet.splitlines() if ln.startswith("PROJECT:")), "")
    return {k.replace(" ", "_"): int(v) for k, v in STAT_RE.findall(line)}


def save_review(key: str, judgment: Dict[str, Any], stats: Dict[str, Any], model: str, seconds: float,
                findings: List[str], allowed: List[str], path: Path = REVIEWS, packet: str = "") -> Dict[str, Any]:
    project, _, day = key.rpartition("@")
    rec = {"key": key, "project": project, "day": day, "model": model, "seconds": round(seconds, 2),
           "judgment": judgment, "stats": stats, "findings": findings, "allowed": allowed,
           "day_stats": day_stats(packet),
           "created": datetime.now(timezone.utc).isoformat(timespec="seconds"), "origin": "local-model"}
    safe_io.append_line(path, json.dumps(rec, ensure_ascii=False))
    return rec


def _read(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    out = []
    for line in safe_io.iter_lines(path):
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def _findings_from_packet(packet: str) -> List[str]:
    lines, on = [], False
    for ln in packet.splitlines():
        if ln.startswith("FINDINGS"):
            on = True
            continue
        if on:
            if not ln.strip():
                break
            if ln.startswith("- ") and ln.strip() != "- none":
                lines.append(ln[2:])
    return lines


def load_reviews(reviews: Path = REVIEWS, labeled: Path = LABELED, include_teacher: bool = True) -> List[Dict[str, Any]]:
    """Latest review per project-day. Local-model reviews win; teacher labels of your own days fill the gaps."""
    best: Dict[str, Dict[str, Any]] = {}
    if include_teacher:
        for r in _read(labeled):
            if r.get("source") != "local":
                continue
            project, _, day = r["key"].rpartition("@")
            best[r["key"]] = {"key": r["key"], "project": project, "day": day, "model": r.get("teacher", "teacher"),
                              "judgment": r["label"], "stats": r.get("label_stats", {}), "allowed": r.get("allowed", []),
                              "findings": _findings_from_packet(r.get("packet", "")), "origin": "teacher",
                              "day_stats": day_stats(r.get("packet", ""))}
    for r in _read(reviews):
        best[r["key"]] = r
    return sorted(best.values(), key=lambda r: (r["day"], r["project"]))


def overall(judgment: Dict[str, Any]) -> Optional[float]:
    vals = [(judgment.get("dimensions", {}).get(d) or {}).get("score") for d in DIMENSIONS]
    vals = [v for v in vals if isinstance(v, int)]
    return round(sum(vals) / len(vals), 2) if vals else None


def load_runs(runs: Path = RUNS) -> List[Dict[str, Any]]:
    out = []
    for p in sorted(runs.glob("*.json")) if runs.exists() else []:
        if p.name == "distil.json":
            continue
        try:
            data = json.loads(safe_io.read_text(p))
        except (OSError, ValueError):
            continue
        if "metrics" in data:
            out.append({"file": p.name, "name": data.get("name", p.stem), "model": data.get("model"),
                        "metrics": data["metrics"],
                        "predictions": [{k: v for k, v in pr.items() if k != "raw"} for pr in data.get("predictions", [])]})
    return out
