"""Weekly digest: where you are lacking, where you improved, and one goal for next week. Offline, no model.

Compares the last 7 days with the 7 before, over the chosen projects' stored reviews.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from .coach import LABEL, TIPS, day_score
from .schema import DIMENSIONS

GOALS = [
    (r"no test run recorded|test run failed|last test run", "Run the tests before you call a task done, on every coding day.", "test_days"),
    (r"one turn changed", "Ask for a plan first and keep every agent turn under 400 changed lines.", None),
    (r"accepted a .*bare|never opened", "Open and skim every file the agent changes before you accept it.", None),
    (r"pasted a secret", "Keep keys in .env; zero secrets pasted into prompts this week.", None),
    (r"risky command", "Zero destructive commands without reviewing them first.", None),
    (r"vague follow-up|fix it' prompts|repeated the same prompt", "Replace every 'fix it' with the exact error and what you expected.", None),
]


def _mean(xs: List[float]) -> Optional[float]:
    return sum(xs) / len(xs) if xs else None


def _window(reviews: List[Dict[str, Any]], start: date, end: date) -> List[Dict[str, Any]]:
    return [r for r in reviews if start.isoformat() <= r["day"] <= end.isoformat()]


def _dims(rs: List[Dict[str, Any]]) -> Dict[str, Optional[float]]:
    out = {}
    for d in DIMENSIONS:
        vals = [(r["judgment"]["dimensions"].get(d) or {}).get("score") for r in rs]
        out[d] = _mean([v for v in vals if isinstance(v, int)])
    return out


def _kinds(rs: List[Dict[str, Any]], sign: str) -> Counter:
    c: Counter = Counter()
    for r in rs:
        for f in r.get("findings") or []:
            if f.startswith(f"[{sign}]"):
                body = f[4:].split(":", 1)[-1]
                body = re.sub(r"\s*\(chat \w+ T\d+\)$", "", body).split(":")[0]
                c[re.sub(r"\d+", "N", body).strip()] += 1
    return c


def _test_days(rs: List[Dict[str, Any]]) -> tuple:
    coding = {r["day"] for r in rs if (r.get("day_stats") or {}).get("lines_changed", 0) > 0}
    tested = {r["day"] for r in rs if (r.get("day_stats") or {}).get("test_runs", 0) > 0 and r["day"] in coding}
    return len(tested), len(coding)


def weekly(reviews: List[Dict[str, Any]], today: Optional[date] = None) -> Dict[str, Any]:
    today = today or date.today()
    this = _window(reviews, today - timedelta(days=6), today)
    last = _window(reviews, today - timedelta(days=13), today - timedelta(days=7))
    if not this:  # nothing this week: digest the most recent active week instead
        latest = max((date.fromisoformat(r["day"]) for r in reviews), default=None)
        if latest is None:
            return {"empty": True, "headline": "No reviewed days yet."}
        today = latest
        this = _window(reviews, today - timedelta(days=6), today)
        last = _window(reviews, today - timedelta(days=13), today - timedelta(days=7))
    s_this = _mean([s for s in map(day_score, this) if s is not None])
    s_last = _mean([s for s in map(day_score, last) if s is not None])
    d_this, d_last = _dims(this), _dims(last)
    scored = {d: v for d, v in d_this.items() if v is not None}
    weakest = min(scored, key=scored.get) if scored else None
    strongest = max(scored, key=scored.get) if scored else None
    deltas = {d: d_this[d] - d_last[d] for d in DIMENSIONS if d_this[d] is not None and d_last[d] is not None}
    improved = max(deltas, key=deltas.get) if deltas and max(deltas.values()) > 0.25 else None
    slipped = min(deltas, key=deltas.get) if deltas and min(deltas.values()) < -0.25 else None
    mistakes, strengths = _kinds(this, "-"), _kinds(this, "+")
    top_mistake = mistakes.most_common(1)[0] if mistakes else None
    fix = next((tip for pat, tip in TIPS if top_mistake and re.search(pat, top_mistake[0])), None)
    best = max(this, key=lambda r: day_score(r) or 0)
    tested, coding = _test_days(this)
    tested_last, coding_last = _test_days(last)
    goal = None
    for pat, text, metric in GOALS:
        if top_mistake and re.search(pat, top_mistake[0]):
            goal = {"text": text, "baseline": f"this week: tests on {tested} of {coding} coding days" if metric == "test_days" else
                    f"this week: {top_mistake[1]} time(s)"}
            break
    if goal is None and weakest:
        goal = {"text": f"Raise {LABEL[weakest]} above {scored[weakest]:.1f} out of 5.", "baseline": f"this week: {scored[weakest]:.1f}"}
    trend = ("up" if s_last is not None and s_this is not None and s_this - s_last > 2 else
             "down" if s_last is not None and s_this is not None and s_this - s_last < -2 else "steady")
    headline = (f"Day score {round(s_this) if s_this is not None else '–'}"
                + (f", {'up' if trend == 'up' else 'down' if trend == 'down' else 'about the same as'} "
                   f"{'from ' if trend != 'steady' else ''}{round(s_last)} last week" if s_last is not None else "")
                + (f". Weakest area: {LABEL[weakest]}." if weakest else "."))
    return {
        "empty": False, "from": (today - timedelta(days=6)).isoformat(), "to": today.isoformat(),
        "days": len({r['day'] for r in this}), "projects": sorted({r["project"] for r in this}),
        "score": None if s_this is None else round(s_this), "score_last": None if s_last is None else round(s_last), "trend": trend,
        "dims": {d: None if v is None else round(v, 2) for d, v in d_this.items()},
        "dims_last": {d: None if v is None else round(v, 2) for d, v in d_last.items()},
        "weakest": weakest, "strongest": strongest, "improved": improved, "slipped": slipped,
        "top_mistake": {"kind": top_mistake[0], "times": top_mistake[1], "fix": fix} if top_mistake else None,
        "top_strength": ({"kind": strengths.most_common(1)[0][0], "times": strengths.most_common(1)[0][1]} if strengths else None),
        "best_day": {"day": best["day"], "project": best["project"], "score": day_score(best)},
        "testing": {"tested": tested, "coding": coding, "tested_last": tested_last, "coding_last": coding_last},
        "goal": goal, "headline": headline,
        # detail for the visual report
        "daily": _daily(this, today),
        "projects_week": _projects(this),
        "mistakes_top": [{"kind": k, "label": _spoken(k), "times": n, "fix": next((tip for pat, tip in TIPS if re.search(pat, k)), None)}
                         for k, n in mistakes.most_common(3)],
        "strengths_top": [{"kind": k, "label": _spoken(k), "times": n} for k, n in strengths.most_common(3)],
        "moments": _moments(this),
        "stats": {"prompts": sum((r.get("day_stats") or {}).get("turns", 0) for r in this),
                  "lines": sum((r.get("day_stats") or {}).get("lines_changed", 0) for r in this),
                  "test_runs": sum((r.get("day_stats") or {}).get("test_runs", 0) for r in this),
                  "failed": sum((r.get("day_stats") or {}).get("failed_commands", 0) for r in this)},
    }


def _spoken(kind: str) -> str:
    from .history_qa import spoken
    return spoken(kind)


def _daily(rs: List[Dict[str, Any]], end: date) -> List[Dict[str, Any]]:
    out = []
    for i in range(6, -1, -1):
        d = (end - timedelta(days=i)).isoformat()
        scores = [s for s in (day_score(r) for r in rs if r["day"] == d) if s is not None]
        out.append({"day": d, "score": round(sum(scores) / len(scores)) if scores else None, "projects": len(scores)})
    return out


def _projects(rs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by: Dict[str, List[int]] = {}
    for r in rs:
        s = day_score(r)
        if s is not None:
            by.setdefault(r["project"], []).append(s)
    return sorted(({"project": p, "score": round(sum(v) / len(v)), "days": len(v)} for p, v in by.items()),
                  key=lambda x: -x["score"])


def _moments(rs: List[Dict[str, Any]]) -> Dict[str, Any]:
    best = {"strength": None, "risk": None}
    for r in sorted(rs, key=lambda r: r["day"], reverse=True):
        for m in (r["judgment"].get("moments") or []):
            k = m.get("kind")
            if k in best and best[k] is None:
                best[k] = {"note": m.get("note", ""), "quote": m.get("quote", ""), "project": r["project"], "day": r["day"]}
    return best


def markdown(d: Dict[str, Any]) -> str:
    if d.get("empty"):
        return d["headline"]
    L = LABEL
    lines = [f"# Hindsight weekly digest ({d['from']} to {d['to']})", "", f"**{d['headline']}**", "",
             f"{d['days']} active day(s) across {', '.join(d['projects'])}.", "", "## Where you are lacking"]
    if d["weakest"]:
        lines.append(f"- Weakest area: **{L[d['weakest']]}** ({d['dims'][d['weakest']]:.1f}/5)")
    if d["slipped"]:
        lines.append(f"- Slipped: **{L[d['slipped']]}** ({d['dims_last'][d['slipped']]:.1f} → {d['dims'][d['slipped']]:.1f})")
    if d["top_mistake"]:
        m = d["top_mistake"]
        lines.append(f"- Most repeated mistake: {m['kind']} ({m['times']}×)" + (f". Fix: {m['fix']}" if m["fix"] else ""))
    t = d["testing"]
    if t["coding"]:
        lines.append(f"- Tests ran on {t['tested']} of {t['coding']} coding day(s)")
    lines += ["", "## Where you improved"]
    if d["improved"]:
        lines.append(f"- **{L[d['improved']]}** went from {d['dims_last'][d['improved']]:.1f} to {d['dims'][d['improved']]:.1f}")
    if d["strongest"]:
        lines.append(f"- Strongest area: **{L[d['strongest']]}** ({d['dims'][d['strongest']]:.1f}/5)")
    if d["top_strength"]:
        lines.append(f"- Kept doing: {d['top_strength']['kind']} ({d['top_strength']['times']}×)")
    b = d["best_day"]
    lines.append(f"- Best day: {b['day']} on {b['project']} (day score {b['score']})")
    if d["goal"]:
        lines += ["", "## Goal for next week", f"- {d['goal']['text']} ({d['goal']['baseline']})"]
    return "\n".join(lines)


def script(d: Dict[str, Any]) -> str:
    """Spoken version (for Listen / Gradium)."""
    if d.get("empty"):
        return d["headline"]
    parts = [f"Your week in Hindsight. {d['headline']}"]
    if d["top_mistake"]:
        parts.append(f"Your most repeated mistake was: {d['top_mistake']['kind']}, {d['top_mistake']['times']} times.")
        if d["top_mistake"]["fix"]:
            parts.append(d["top_mistake"]["fix"])
    if d["improved"]:
        parts.append(f"Good news: your {LABEL[d['improved']]} improved.")
    if d["goal"]:
        parts.append(f"Your goal for next week: {d['goal']['text']}")
    return " ".join(parts)
