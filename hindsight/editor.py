"""Editor signals (opt-in, written by the VS Code extension) turned into review findings.

The extension logs, per day, which files you viewed and for how long, which you edited by hand, and the editor's
error count (~/.hindsight/editor/YYYY-MM-DD.jsonl; paths and counts only). Joined with the files the agent changed
that day, this answers what agent logs cannot: did you actually look at what the agent wrote?
"""
from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional

from .models import Chat

EDITOR_DIR = Path(os.environ.get("HINDSIGHT_EDITOR_DIR", Path.home() / ".hindsight" / "editor"))
MIN_VIEW_SECONDS = 5
MIN_UNREAD_LINES = 50


def load_events(day: date, workspaces: List[str], directory: Path = EDITOR_DIR) -> Optional[List[dict]]:
    """Events for one day and workspace(s); None when editor tracking was off that day."""
    path = directory / f"{day.isoformat()}.jsonl"
    if not path.exists():
        return None
    roots = {os.path.realpath(w) for w in workspaces if w}
    out = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if os.path.realpath(rec.get("ws") or "") in roots:
            out.append(rec)
    return out or None


def _rel(path: str, roots: List[str]) -> str:
    for r in roots:
        if r and path.startswith(r.rstrip("/") + "/"):
            return path[len(r.rstrip("/")) + 1:]
    return path


def findings(chats: List[Chat], day: date, directory: Path = EDITOR_DIR):
    """(dimension, polarity, message) tuples; empty when there is no editor data for this day."""
    roots = sorted({c.cwd for c in chats if c.cwd})
    events = load_events(day, roots, directory)
    if not events:
        return []
    agent: Dict[str, int] = {}
    for c in chats:
        for t in c.turns:
            for e in t.edits:
                f = _rel(e.path, roots)
                agent[f] = agent.get(f, 0) + e.added + e.removed
    viewed: Dict[str, int] = {}
    hand: Dict[str, int] = {}
    errors = None
    for ev in events:
        if ev.get("type") == "view":
            viewed[ev["file"]] = viewed.get(ev["file"], 0) + int(ev.get("seconds", 0))
        elif ev.get("type") == "human_edit":
            hand[ev["file"]] = hand.get(ev["file"], 0) + int(ev.get("lines", 0))
        elif ev.get("type") == "diagnostics":
            errors = int(ev.get("errors", 0))
    out = []
    if agent:
        seen = [f for f in agent if viewed.get(f, 0) >= MIN_VIEW_SECONDS]
        unread = sorted((f for f in agent if f not in seen and agent[f] >= MIN_UNREAD_LINES), key=lambda f: -agent[f])
        if len(seen) * 2 >= len(agent):
            out.append(("verification", +1, f"opened {len(seen)} of {len(agent)} files the agent changed in the editor"))
        if unread:
            names = ", ".join(Path(f).name for f in unread[:3])
            out.append(("verification", -1, f"never opened {len(unread)} file(s) the agent changed ({names})"))
        refined = [f for f in agent if hand.get(f)]
        if refined:
            out.append(("design", +1, f"edited the agent's code by hand in {len(refined)} file(s)"))
    if errors:
        out.append(("debugging", -1, f"editor showed {errors} error(s) at the end of the day"))
    return out
