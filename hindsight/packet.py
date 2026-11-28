"""Build the compact, redacted evidence packet the model reads for one (project, day)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Set

from . import editor
from .ingest import Day
from .models import Chat, Turn
from .redact import redact
from .signals import Finding, applicable_dimensions, find, letter

MAX_PACKET_CHARS = 9000
MAX_TURNS = 12
MAX_EXCERPT_LINES = 40


def short(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


@dataclass
class Packet:
    key: str
    text: str
    allowed: List[str]
    findings: List[Finding]


def _turn_weight(t: Turn, flagged: Set[int]) -> float:
    return (t.lines_changed ** 0.5) + 3 * sum(c.failed for c in t.commands) + 2 * len(t.tests) \
        + 4 * (t.index in flagged) + min(len(t.prompt), 600) / 120


def _select(chats: List[Chat], findings: List[Finding]) -> Dict[int, Set[int]]:
    scored = []
    for ci, chat in enumerate(chats):
        flagged = {f.turn for f in findings if f.chat == letter(ci) and f.turn is not None}
        scored.extend((_turn_weight(t, flagged), ci, t.index) for t in chat.turns)
    picked: Dict[int, Set[int]] = {}
    for _, ci, ti in sorted(scored, reverse=True)[:MAX_TURNS]:
        picked.setdefault(ci, set()).add(ti)
    return picked


def _tool_summary(t: Turn) -> str:
    """Distinct agent tools worth showing (plan mode, subagents, skills, browser/MCP), harness bookkeeping dropped."""
    seen: List[str] = []
    for x in t.tools:
        name = x.split(":")[0]
        if name.startswith("mcp__ccd_") or name in ("TodoWrite", "TaskStop", "Monitor", "SendMessage"):
            continue
        if name.startswith("mcp__"):
            parts = name.split("__")
            x = f"{parts[1]} tool" if len(parts) > 2 else name
        x = short(x, 70)
        if x not in seen:
            seen.append(x)
    return ", ".join(seen[:5]) + (f" (+{len(seen) - 5} more)" if len(seen) > 5 else "")


def _turn_lines(t: Turn, label: str) -> List[str]:
    out = [f"  [{label}] DEV: \"{short(t.prompt, 420)}\"" + (f" [+{t.images} image(s)]" if t.images else "")]
    tools = _tool_summary(t)
    if tools:
        out.append(f"    TOOLS: {tools}")
    if t.edits:
        files = ", ".join(f"{e.path.split('/')[-1]} +{e.added}/-{e.removed}" for e in t.edits[:5])
        out.append(f"    EDITS: {files}" + (f" (+{len(t.edits) - 5} more)" if len(t.edits) > 5 else ""))
    shown = [c for c in t.commands if c.is_test or c.failed][:4]
    for c in shown:
        status = "FAILED" if c.failed else "ok"
        out.append(f"    RAN: {short(c.cmd, 90)} -> {status}" + (f" | {short(c.output_tail, 110)}" if c.failed else ""))
    if len(t.commands) > len(shown):
        out.append(f"    (+{len(t.commands) - len(shown)} other commands)")
    if t.agent_text:
        out.append(f"    AGENT: \"{short(t.agent_text, 260)}\"")
    return out


def _excerpts(chats: List[Chat]) -> List[str]:
    edits = sorted((e for c in chats for t in c.turns for e in t.edits if e.added_text.strip()),
                   key=lambda e: -e.added)
    out, budget, seen = [], MAX_EXCERPT_LINES, set()
    for e in edits:
        if e.path in seen or budget <= 0:
            continue
        seen.add(e.path)
        lines = [ln for ln in e.added_text.splitlines() if ln.strip()][: min(12, budget)]
        budget -= len(lines)
        out.append(f"--- {e.path.split('/')[-1]}")
        out.extend("  " + ln[:140] for ln in lines)
    return out


def build(day: Day) -> Packet:
    chats = day.chats
    findings = find(chats)
    # Opt-in editor signals from the VS Code extension (did you open what the agent changed?), when present.
    findings += [Finding(dim, pol, msg) for dim, pol, msg in editor.findings(chats, day.day)]
    allowed = applicable_dimensions(chats, findings)
    turns = [t for c in chats for t in c.turns]
    picked = _select(chats, findings)
    work: List[str] = []
    for ci, chat in enumerate(chats):
        chosen = picked.get(ci, set())
        work.append(f"Chat {letter(ci)} ({chat.provider}, {len(chat.turns)} turns):")
        for t in chat.turns:
            if t.index in chosen:
                work.extend(_turn_lines(t, f"{letter(ci)}{t.index}"))
        if len(chosen) < len(chat.turns):
            work.append(f"  (+{len(chat.turns) - len(chosen)} smaller turns omitted)")
    sections = [
        f"SCORE ONLY: {', '.join(allowed) or 'none'}",
        f"PROJECT: {day.project} | DAY: {day.day.isoformat()} | chats: {len(chats)} | turns: {len(turns)} | "
        f"lines changed: {sum(t.lines_changed for t in turns)} | test runs: {sum(len(t.tests) for t in turns)} | "
        f"failed commands: {sum(c.failed for t in turns for c in t.commands)}",
        "FINDINGS (measured, already final):\n" + ("\n".join(f.line() for f in findings[:14]) or "- none"),
        "WORK:\n" + "\n".join(work),
    ]
    excerpt = _excerpts(chats)
    if excerpt:
        sections.append("ADDED CODE (excerpts):\n" + "\n".join(excerpt))
    text = redact("\n\n".join(sections))[:MAX_PACKET_CHARS]
    return Packet(key=day.key, text=text, allowed=allowed, findings=findings)
