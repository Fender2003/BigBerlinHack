"""Ask your history: spoken questions answered with ClickHouse (chDB) queries over every stored review.

question -> (intent, time window, projects) -> one fixed, parameterised SQL statement -> a short spoken answer.
Offline and deterministic (no model); Gradium only turns speech into the question and the answer back into speech.
Every answer returns the SQL it ran, so the dashboard can show it.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

from . import analytics

DIMS = ["prompt_craft", "design", "debugging", "verification", "security"]
LABEL = {"prompt_craft": "prompt craft", "design": "design", "debugging": "debugging", "verification": "verification",
         "security": "security", "day_score": "day score"}
DIM_WORDS = [("prompt_craft", r"prompt"), ("design", r"design|architect"), ("debugging", r"debug"),
             ("verification", r"verif|testing quality"), ("security", r"secur|secret|safe")]

# Fixed statements; every value is a query parameter. {projects:String} = chosen projects joined by ASCII 31 ('' = all).
SQL = {
    "mistakes": "SELECT kind, dimension, count() AS times, uniqExact(day) AS days FROM findings "
                "WHERE positive = 0 AND day BETWEEN {start:Date} AND {end:Date} AND (has(splitByChar(char(31), {projects:String}), project) OR {projects:String} = '') GROUP BY kind, dimension ORDER BY times DESC LIMIT 3",
    "strengths": "SELECT kind, dimension, count() AS times FROM findings "
                 "WHERE positive = 1 AND day BETWEEN {start:Date} AND {end:Date} AND (has(splitByChar(char(31), {projects:String}), project) OR {projects:String} = '') GROUP BY kind, dimension ORDER BY times DESC LIMIT 3",
    "projects": "SELECT project, round(avg(day_score)) AS score, count() AS days FROM reviews "
                "WHERE day_score IS NOT NULL AND day BETWEEN {start:Date} AND {end:Date} AND (has(splitByChar(char(31), {projects:String}), project) OR {projects:String} = '') GROUP BY project ORDER BY score DESC, days DESC LIMIT 3",
    "testing": "SELECT countIf(test_runs > 0) AS tested, count() AS coding, sum(test_runs) AS runs FROM reviews "
               "WHERE lines_changed > 0 AND day BETWEEN {start:Date} AND {end:Date} AND (has(splitByChar(char(31), {projects:String}), project) OR {projects:String} = '')",
    "areas": "SELECT round(avg(day_score)) AS day_score, round(avg(prompt_craft), 2) AS prompt_craft, "
             "round(avg(design), 2) AS design, round(avg(debugging), 2) AS debugging, "
             "round(avg(verification), 2) AS verification, round(avg(security), 2) AS security, count() AS days "
             "FROM reviews WHERE day BETWEEN {start:Date} AND {end:Date} AND (has(splitByChar(char(31), {projects:String}), project) OR {projects:String} = '')",
    "weekday": "SELECT dateName('weekday', any(day)) AS weekday, round(avg(day_score)) AS score, count() AS days FROM reviews "
               "WHERE day_score IS NOT NULL AND day BETWEEN {start:Date} AND {end:Date} AND (has(splitByChar(char(31), {projects:String}), project) OR {projects:String} = '') GROUP BY toDayOfWeek(day) HAVING days >= 2 ORDER BY score DESC LIMIT 1",
}


SPOKEN = [
    (r"one turn changed", "very large single-turn edits"),
    (r"no test run recorded", "changing code without running any tests"),
    (r"last test run of the day failed", "ending the day with failing tests"),
    (r"test run failed", "failing test runs"),
    (r"test run passed", "running tests that pass"),
    (r"risky command", "running risky commands"),
    (r"pasted a secret", "pasting secrets into prompts"),
    (r"repeated the same prompt", "repeating the same prompt"),
    (r"vague follow-up|fix it' prompts", "vague 'fix it' prompts"),
    (r"accepted a .*bare", "accepting big changes with a bare ok"),
    (r"never opened", "not opening files the agent changed"),
    (r"detailed prompt", "writing detailed prompts with acceptance criteria"),
    (r"error output", "sharing the exact error output"),
    (r"asked for a plan|plan mode", "planning before the agent edits"),
    (r"check to run", "giving the agent a check to run"),
    (r"screenshot", "attaching screenshots as context"),
]


def spoken(kind: str) -> str:
    for pat, text in SPOKEN:
        if re.search(pat, kind):
            return text
    return re.sub(r"\s*\(.*?\)", "", kind).replace(" N ", " many ")


def window(q: str, today: Optional[date] = None) -> Tuple[date, date, str]:
    """(start, end, spoken phrase) for the time window named in the question; default the last 30 days."""
    t = today or date.today()
    m = re.search(r"last (\d{1,3}) days", q)
    if m:
        n = int(m.group(1))
        return t - timedelta(days=n - 1), t, f"in the last {n} days"
    if "today" in q:
        return t, t, "today"
    if "yesterday" in q:
        return t - timedelta(days=1), t - timedelta(days=1), "yesterday"
    if "last week" in q:
        return t - timedelta(days=13), t - timedelta(days=7), "last week"
    if "this week" in q or re.search(r"\bweek\b", q.replace("day of the week", "")):
        return t - timedelta(days=6), t, "this week"
    if "last month" in q:
        first = t.replace(day=1)
        prev_end = first - timedelta(days=1)
        return prev_end.replace(day=1), prev_end, "last month"
    if "this month" in q or "month" in q:
        return t.replace(day=1), t, "this month"
    if re.search(r"ever|all time|overall|always", q) or re.search(r"which day|weekday|day of the week", q):
        return date(2000, 1, 1), t, "overall"
    return t - timedelta(days=29), t, "in the last 30 days"


def intent(q: str) -> Optional[str]:
    if re.search(r"which day|weekday|day of the week", q):
        return "weekday"
    if re.search(r"mistake|wrong|problem|issue|weak|bad habit|lack", q):
        return "mistakes"
    if re.search(r"good at|strength|doing well|best habit", q):
        return "strengths"
    if re.search(r"which project|best project|worst project|projects?\b.*(best|worst|score)|leaderboard", q):
        return "projects"
    if re.search(r"how often.*test|run(ning)? tests|testing habit|test runs", q):
        return "testing"
    if re.search(r"better|worse|improv|trend|progress|chang|compared", q):
        return "trend"
    if re.search(r"average|score|how (is|are|was|were|am|did)", q):
        return "areas"
    return None


def _dim(q: str) -> Optional[str]:
    return next((d for d, pat in DIM_WORDS if re.search(pat, q)), None)


def answer(question: str, reviews: List[Dict[str, Any]], projects: List[str],
           today: Optional[date] = None) -> Optional[Dict[str, Any]]:
    """Fixed-template fallback for Ask: {'answer', 'sql', 'rows'}, or None when the question is not a history question.

    Used when the fine-tuned SQL model (nl2sql) is off or its query is refused; values only ever travel as parameters.
    """
    q = " ".join((question or "").lower().split())
    kind = intent(q)
    if kind is None:
        return None
    start, end, when = window(q, today)
    params = {"start": start.isoformat(), "end": end.isoformat(), "projects": "\x1f".join(projects)}
    if kind == "trend":
        span = (end - start).days + 1
        prev = {**params, "start": (start - timedelta(days=span)).isoformat(), "end": (start - timedelta(days=1)).isoformat()}
        now_rows = analytics.query(reviews, SQL["areas"], params)
        prev_rows = analytics.query(reviews, SQL["areas"], prev)
        d = _dim(q) or "day_score"
        a, b = (now_rows[0].get(d) if now_rows else None), (prev_rows[0].get(d) if prev_rows else None)
        if a is None:
            text = f"I have no reviewed days {when}."
        elif b is None:
            text = f"Your {LABEL[d]} is {a} {when}; there is nothing to compare it with before that."
        else:
            diff = float(a) - float(b)
            verdict = "better" if diff > 0.05 else "worse" if diff < -0.05 else "about the same"
            text = f"Your {LABEL[d]} is {verdict}: {a} {when}, compared with {b} the {span} days before."
        return {"answer": text, "sql": SQL["areas"], "rows": now_rows + prev_rows, "kind": kind}
    rows = analytics.query(reviews, SQL[kind], params)
    if kind == "mistakes":
        text = (f"{when.capitalize()}, your most common mistake was {spoken(rows[0]['kind'])}, {rows[0]['times']} times on "
                f"{rows[0]['days']} day{'s' if rows[0]['days'] != 1 else ''}."
                + (f" Next: {spoken(rows[1]['kind'])}, {rows[1]['times']} times." if len(rows) > 1 else "")
                if rows else f"No rule-based mistakes {when}. Nice.")
    elif kind == "strengths":
        text = (f"{when.capitalize()}, your strongest habit was {spoken(rows[0]['kind'])}, {rows[0]['times']} times."
                if rows else f"I found no strengths recorded {when} yet.")
    elif kind == "projects":
        text = (f"{when.capitalize()}, your best project was {rows[0]['project']} with an average day score of "
                f"{rows[0]['score']} over {rows[0]['days']} day{'s' if rows[0]['days'] != 1 else ''}."
                + (f" Then {rows[1]['project']} at {rows[1]['score']}." if len(rows) > 1 else "")
                if rows else f"No reviewed projects {when}.")
    elif kind == "testing":
        r = rows[0] if rows else {}
        coding = int(r.get("coding") or 0)
        text = (f"{when.capitalize()}, you ran tests on {r['tested']} of {coding} coding days, {r['runs']} test runs in total."
                if coding else f"No coding days with changes {when}.")
    elif kind == "weekday":
        text = (f"{when.capitalize()}, you did your best work on {rows[0]['weekday']}s, average day score {rows[0]['score']}."
                if rows else f"I need at least two reviewed days per weekday {when}.")
    else:  # areas
        r = rows[0] if rows else {}
        d = _dim(q)
        if not r or not r.get("days"):
            text = f"I have no reviewed days {when}."
        elif d:
            text = f"{when.capitalize()}, your {LABEL[d]} averages {r[d]} out of 5 over {r['days']} reviewed days."
        else:
            weakest = min((x for x in DIMS if r.get(x) is not None), key=lambda x: r[x], default=None)
            span = f"across {r['days']} project{'s' if r['days'] != 1 else ''}" if start == end else f"over {r['days']} reviewed days"
            text = (f"{when.capitalize()}, your average day score is {r['day_score']} {span}."
                    + (f" Weakest area: {LABEL[weakest]} at {r[weakest]}." if weakest else ""))
    return {"answer": text, "sql": SQL[kind], "rows": rows, "kind": kind}
