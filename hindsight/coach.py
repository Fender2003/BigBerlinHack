"""Answer short spoken questions about your reviews ("how did I do today?", "what should I focus on?").

Deterministic and offline: keyword intents over the stored reviews, no model call. Voice (Gradium) only turns
speech into this question and the answer back into speech.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from .schema import DIMENSIONS
from .store import overall

LABEL = {"prompt_craft": "prompt craft", "design": "design", "debugging": "debugging",
         "verification": "verification", "security": "security"}
DIM_WORDS = [
    ("prompt_craft", r"prompt"), ("design", r"design|architect|plan"), ("debugging", r"debug|bug|fix"),
    ("verification", r"verif|test|check"), ("security", r"secur|secret|safe|risk"),
]
TIPS = [
    (r"vague follow-up|fix it' prompts", "Name the file, the expected behaviour and one constraint instead of saying fix it."),
    (r"no test run recorded|last test run of the day failed|test run failed",
     "End each change by telling the agent which command proves it works, and have it run that command."),
    (r"pasted a secret", "Keep keys in a dot env file and mention the variable name, never paste the key into a prompt."),
    (r"risky command", "Ask the agent to show destructive commands like force push before it runs them."),
    (r"one turn changed", "Ask for a plan first, then let the agent change one file at a time."),
    (r"accepted a .*bare|never opened", "Open the files the agent changed and skim the diff before accepting it."),
    (r"repeated the same prompt", "When an answer is wrong, say what is wrong and why instead of sending the prompt again."),
]
KEEP = [
    (r"test run passed|check to run|test-first", "you run checks on the agent's work"),
    (r"acceptance criteria", "your prompts say what done looks like"),
    (r"error output", "you give the agent real error output"),
    (r"plan|clarifying questions", "you plan before the agent edits"),
    (r"screenshot|CLAUDE\.md|explained why", "you give the agent context it cannot see"),
    (r"opened \d+ of \d+ files|edited the agent's code by hand", "you read and refine what the agent writes"),
]


def day_score(r: Dict[str, Any]) -> Optional[int]:
    o = overall(r["judgment"])
    return None if o is None else round(o * 20)


def _spoken_day(d: str) -> str:
    t = date.today()
    if d == t.isoformat():
        return "today"
    if d == (t - timedelta(days=1)).isoformat():
        return "yesterday"
    try:
        return date.fromisoformat(d).strftime("%A %B %-d")
    except ValueError:
        return d


def _when(d: str) -> str:
    s = _spoken_day(d)
    return s if s in ("today", "yesterday") else f"on {s}"


def _recent(reviews: List[Dict[str, Any]], days: int = 14) -> List[Dict[str, Any]]:
    keep = sorted({r["day"] for r in reviews})[-days:]
    return [r for r in reviews if r["day"] in keep]


def _top(reviews: List[Dict[str, Any]], sign: str, table) -> Optional[tuple]:
    c: Counter = Counter()
    for r in _recent(reviews):
        for f in r.get("findings") or []:
            if f.startswith(f"[{sign}]"):
                for i, (pat, _) in enumerate(table):
                    if re.search(pat, f):
                        c[i] += 1
    if not c:
        return None
    i, n = c.most_common(1)[0]
    return table[i][1], n


def _streak(reviews: List[Dict[str, Any]]) -> int:
    days = {r["day"] for r in reviews}
    d = date.today()
    if d.isoformat() not in days:
        d -= timedelta(days=1)
    n = 0
    while d.isoformat() in days:
        n += 1
        d -= timedelta(days=1)
    return n


def answer(question: str, reviews: List[Dict[str, Any]]) -> str:
    q = (question or "").lower()
    if not reviews:
        return "I have no reviews yet. Run a review first, then ask me again."
    reviews = sorted(reviews, key=lambda r: (r["day"], r["project"]))
    projects = {r["project"].lower(): r["project"] for r in reviews}
    named = next((projects[p] for p in sorted(projects, key=len, reverse=True) if p and p in q), None)
    pool = [r for r in reviews if r["project"] == named] if named else reviews
    latest = pool[-1]

    if re.search(r"streak|in a row", q):
        n = _streak(reviews)
        return f"You have a {n} day streak of AI coding days." if n else "No active streak right now. Today is a good day to start one."
    if re.search(r"focus|improve|better|work on|fix next|mistake|weak", q):
        top = _top(pool, "-", TIPS)
        return (f"Focus next: {top[0]} That came up {top[1]} times in your recent days."
                if top else "Nothing stands out to fix in your recent days. Nice work.")
    if re.search(r"good|strength|keep|well|best", q) and not re.search(r"how (did|am|was)", q):
        top = _top(pool, "+", KEEP)
        return f"Keep doing this: {top[0]}. I saw it {top[1]} times recently." if top else "I need a few more reviewed days to spot your strengths."
    for dim, pat in DIM_WORDS:
        if re.search(pat, q):
            vals = [r["judgment"]["dimensions"][dim]["score"] for r in pool
                    if (r["judgment"]["dimensions"].get(dim) or {}).get("score") is not None]
            if not vals:
                return f"I have not scored your {LABEL[dim]} yet{' on ' + named if named else ''}."
            last = next(r for r in reversed(pool) if (r["judgment"]["dimensions"].get(dim) or {}).get("score") is not None)
            reason = last["judgment"]["dimensions"][dim]["reason"]
            return (f"Your {LABEL[dim]} averages {sum(vals) / len(vals):.1f} out of 5 over {len(vals)} days. "
                    f"Most recently, {_when(last['day'])}: {reason}")
    s = day_score(latest)
    where = f" on {latest['project']}"
    return (f"Your latest day{where}, {_spoken_day(latest['day'])}, scored {s if s is not None else 'no score'} out of 100. "
            f"{latest['judgment'].get('summary', '')}")


def review_script(r: Dict[str, Any]) -> str:
    """A short spoken version of one review (what the Listen button reads)."""
    j = r["judgment"]
    parts = [f"Hindsight review for {r['project']}, {_spoken_day(r['day'])}. Day score {day_score(r) or 'not available'}.",
             j.get("summary", "")]
    scored = [(d, (j["dimensions"].get(d) or {})) for d in DIMENSIONS]
    for d, v in scored:
        if v.get("score") is not None:
            parts.append(f"{LABEL[d]}: {v['score']} out of 5. {v.get('reason', '')}")
    for m in (j.get("moments") or [])[:1]:
        parts.append(("Watch out: " if m.get("kind") == "risk" else "Nice: ") + m.get("note", ""))
    return " ".join(p.strip() for p in parts if p.strip())
