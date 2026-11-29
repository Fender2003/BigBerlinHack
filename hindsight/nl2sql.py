"""Ask your history in plain English: a small fine-tuned model (Qwen3.5-0.8B, distil labs) writes one ClickHouse query.

Separate from the reviewer: its own model server (127.0.0.1:8082), its own adapter (models/sql-0.8b-adapter), its own
training data (data/sql-upload). The generated SQL only runs if `guard()` accepts it: one SELECT over our two tables,
no table functions or settings, read-only session settings and a row cap; anything else falls back to the fixed
templates in history_qa.py.
"""
from __future__ import annotations

import datetime as dt
import os
import re
from typing import Any, Dict, List, Optional

import httpx

SQL_URL = os.environ.get("HINDSIGHT_SQL_BASE_URL", "http://127.0.0.1:8082/v1")
SQL_MODEL = os.environ.get("HINDSIGHT_SQL_MODEL", "default_model")

FINDING_KINDS = [
    # positive = 1
    ("test run passed", "verification", 1), ("gave the agent a check to run and it ran commands", "verification", 1),
    ("asked for an independent review of the change", "verification", 1),
    ("detailed prompt with constraints or acceptance criteria", "prompt_craft", 1),
    ("attached N screenshot(s)/image(s) as context", "prompt_craft", 1), ("corrected the agent and explained why", "prompt_craft", 1),
    ("shared concrete error output with the agent", "debugging", 1),
    ("asked for a plan, trade-offs or structure", "design", 1), ("used plan mode before letting the agent edit", "design", 1),
    # positive = 0
    ("N lines changed today and no test run recorded", "verification", 0), ("test run failed", "verification", 0),
    ("one turn changed N lines (hard to review)", "design", 0),
    ("repeated the same prompt instead of adding information", "prompt_craft", 0),
    ("vague follow-up prompt (N words)", "prompt_craft", 0),
    ("pasted a secret/credential into the prompt", "security", 0), ("risky command run", "security", 0),
]

# The model's instructions (a prompt, not a query: nothing here is ever executed).
_TASK_TEMPLATE = """You translate a developer's question about their own coding history into one ClickHouse SQL query.

The database (ClickHouse) has two tables. Each row of `reviews` is one project-day: one project worked on, on one day.

CREATE TABLE reviews (key String, project String, day Date, origin String, model String,
  day_score Nullable(UInt8),        -- overall day score 0-100
  prompt_craft Nullable(UInt8), design Nullable(UInt8), debugging Nullable(UInt8),
  verification Nullable(UInt8), security Nullable(UInt8),   -- area scores 1-5, NULL when the day had no evidence
  turns UInt32,                     -- prompts sent to the agent that day
  lines_changed UInt32, test_runs UInt32, failed_commands UInt32,
  summary String)
CREATE TABLE findings (key String, project String, day Date,
  positive UInt8,                   -- 1 = good habit, 0 = mistake
  dimension String,                 -- prompt_craft | design | debugging | verification | security
  message String,                   -- full text, e.g. 'one turn changed 412 lines (hard to review)'
  kind String)                      -- message with numbers replaced by N, see the list

Finding kinds (kind, dimension, positive):
{KINDS}

The user message gives today's date, the project names, and the question. Answer with ONE SELECT statement in
ClickHouse syntax and nothing else: no explanation, no comments, no markdown code fences.

Conventions:
- Dates: use the given date as a literal, e.g. toDate('2026-11-29'); never today() or now().
  "today" = day = that date; "yesterday" = that date - 1; "last N days" / "past week" = day >= that date - (N-1)
  (past week: N = 7); "this week" = day >= toStartOfWeek(that date, 1); "last week" = the previous Monday-Sunday
  week; "this month" = day >= toStartOfMonth(that date); "last month" = the previous calendar month;
  "in <Month>" = that month of the current year (or the given year).
- "score" or "how did I do" without an area means day_score; "security", "testing/verification", "prompts",
  "debugging", "design/planning" mean those area columns.
- Averages: round(avg(x), 1). Percentages: round(100 * part / total, 1).
- Names: use project names exactly as listed. "hackathon projects" or a partial name = project ILIKE '%part%'.
- "mistakes", "problems", "bad habits" = findings with positive = 0; "good habits", "strengths" = positive = 1.
  Specific habits match kind exactly (from the list), e.g. pasted keys = kind = 'pasted a secret/credential into the prompt'.
- "how many days" = count() of reviews rows (project-days); "on how many different days" = uniqExact(day).
- "per/by/each X" = GROUP BY X and include X in the output. "which/what project ... most/best" = aggregate per
  project, ORDER BY the aggregate DESC, LIMIT 1, and return the project with the value.
- Trends "over time" = group by toStartOfWeek(day, 1) AS week (or toStartOfMonth(day) AS month), ORDER BY it.
- Lists of days or findings: ORDER BY day DESC and LIMIT 20 unless the question says how many.
- Only the two tables above; never INSERT, UPDATE, DELETE, ALTER, DROP or table functions."""
TASK = _TASK_TEMPLATE.replace("{KINDS}", "\n".join(f"- '{k}', {d}, {p}" for k, d, p in FINDING_KINDS))


def prompt(question: str, today: str, projects: List[str]) -> str:
    return f"Today: {today}\nProjects: {', '.join(projects)}\n\nQuestion: {question.strip()}"


# --- guard: only a single read-only SELECT over reviews / findings ---------------------------------------------------
_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|alter|drop|create|truncate|rename|attach|detach|optimize|grant|revoke|kill|system|"
    r"set|settings|into|outfile|infile|format|file|url|s3|remote|remoteSecure|mysql|postgresql|jdbc|odbc|hdfs|"
    r"input|executable|dictionary|cluster|numbers|generateRandom|merge|view)\b|\bsystem\.|;.*\S|--|/\*", re.I)
_TABLES = re.compile(r"\b(?:from|join)\s+([A-Za-z_][\w.]*)", re.I)


def clean(text: str) -> str:
    """The model's answer -> bare SQL (strip code fences / trailing semicolon a small model sometimes adds)."""
    t = text.strip()
    m = re.search(r"```(?:sql)?\s*(.*?)```", t, re.S | re.I)
    if m:
        t = m.group(1).strip()
    return t.rstrip().rstrip(";").strip()


def guard(sql: str) -> Optional[str]:
    """None if the query is allowed, else the reason it is refused."""
    s = sql.strip()
    if not re.match(r"(?is)^\s*(with\b.*?\bselect\b|select\b)", s):
        return "not a SELECT"
    if len(s) > 2000:
        return "too long"
    bare = re.sub(r"'(?:[^'\\]|\\.)*'", "''", s)  # string literals may contain any words
    if _FORBIDDEN.search(bare):
        return "uses a statement or function that is not allowed"
    ctes = {m.lower() for m in re.findall(r"\b([A-Za-z_]\w*)\s+AS\s*\(", bare, re.I)}
    for t in _TABLES.findall(bare):
        if t.lower() not in {"reviews", "findings"} | ctes:
            return f"unknown table {t}"
    return None


def generate(question: str, today: Optional[str] = None, projects: Optional[List[str]] = None,
             base_url: str = SQL_URL, model: str = SQL_MODEL, timeout: float = 60.0) -> str:
    today = today or dt.date.today().isoformat()
    r = httpx.post(f"{base_url}/chat/completions", timeout=timeout, json={
        "model": model, "temperature": 0, "max_tokens": 300,
        "messages": [{"role": "system", "content": TASK},
                     {"role": "user", "content": prompt(question, today, projects or [])}]})
    r.raise_for_status()
    return clean(r.json()["choices"][0]["message"]["content"] or "")


def available(base_url: str = SQL_URL) -> bool:
    try:
        return httpx.get(f"{base_url}/models", timeout=1.5).status_code == 200
    except httpx.HTTPError:
        return False


def _fmt(v: Any) -> str:
    if isinstance(v, float):
        return f"{v:.1f}".rstrip("0").rstrip(".")
    return str(v)


def describe(rows: List[Dict[str, Any]]) -> str:
    """A short spoken-style sentence from the result rows (no second model needed)."""
    if not rows:
        return "Nothing in your history matches that."
    label = lambda k: k.replace("_", " ")  # noqa: E731
    if len(rows) == 1:
        r = rows[0]
        if len(r) == 1:
            k, v = next(iter(r.items()))
            return f"{label(k)[:1].upper()}{label(k)[1:]}: {_fmt(v)}."
        text = "; ".join(f"{label(k)} {_fmt(v)}" for k, v in r.items())
        return text[:1].upper() + text[1:] + "."
    parts = [", ".join(_fmt(v) for v in list(r.values())[:3]) for r in rows[:3]]
    more = f"; and {len(rows) - 3} more" if len(rows) > 3 else ""
    return f"{len(rows)} results: " + "; ".join(parts) + more + "."


def log(event: Dict[str, Any]) -> None:
    """Append one Ask event to logs/ask.jsonl (question, model SQL, guard verdict, rows, errors, timing). Local only."""
    import json
    import time as _t
    from . import safe_io
    from .store import ROOT
    try:
        safe_io.append_line(ROOT / "logs" / "ask.jsonl", json.dumps({"ts": _t.strftime("%Y-%m-%d %H:%M:%S"), **event}, default=str))
    except (OSError, ValueError):
        pass


def ask(question: str, reviews: List[Dict[str, Any]], today: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Question -> model-written SQL -> guarded read-only run -> answer. None when the model is not running or its
    SQL is refused / fails (the caller falls back to the fixed templates)."""
    import time as _t
    from . import analytics
    t0 = _t.time()
    if not available():
        log({"question": question, "step": "model not running on :8082"})
        return None
    projects = sorted({r["project"] for r in reviews})
    try:
        sql = generate(question, today, projects)
    except httpx.HTTPError as exc:
        log({"question": question, "step": "model request failed", "error": repr(exc)})
        return None
    why = guard(sql)
    if why:
        log({"question": question, "sql": sql, "step": "refused by guard", "error": why})
        return {"refused": why, "sql": sql}
    try:
        rows = analytics.run_select(reviews, sql)
    except Exception as exc:  # noqa: BLE001 - invalid SQL from the model -> fall back
        log({"question": question, "sql": sql, "step": "query failed", "error": str(exc).splitlines()[0][:300]})
        return {"refused": f"query failed: {str(exc).splitlines()[0][:120]}", "sql": sql}
    log({"question": question, "sql": sql, "step": "answered", "rows": len(rows), "seconds": round(_t.time() - t0, 2),
         "answer": describe(rows)})
    return {"answer": describe(rows), "sql": sql, "rows": rows[:50], "columns": list(rows[0]) if rows else []}
