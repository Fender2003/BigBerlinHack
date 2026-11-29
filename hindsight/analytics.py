"""Local analytics on your review history with chDB (embedded ClickHouse: in-process, on-disk, no server, offline).

`sync()` mirrors the review store into ClickHouse tables at data/hindsight.chdb; `insights()` runs the SQL behind the
dashboard's Insights tab; `run_sql()` backs `hindsight sql` (read-only statements only).
"""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .schema import DIMENSIONS
from .store import ROOT, day_stats, overall

DB_PATH = ROOT / "data" / "hindsight.chdb"
_LOCK = threading.Lock()  # one chDB session per process; serialise access from the threaded HTTP server
_SESSION = None
_SYNCED: Optional[str] = None

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS reviews (
        key String, project LowCardinality(String), day Date, origin LowCardinality(String), model String,
        day_score Nullable(UInt8), prompt_craft Nullable(UInt8), design Nullable(UInt8), debugging Nullable(UInt8),
        verification Nullable(UInt8), security Nullable(UInt8),
        turns UInt32, lines_changed UInt32, test_runs UInt32, failed_commands UInt32, summary String
    ) ENGINE = MergeTree ORDER BY (project, day)""",
    """CREATE TABLE IF NOT EXISTS findings (
        key String, project LowCardinality(String), day Date, positive UInt8, dimension LowCardinality(String),
        message String, kind String
    ) ENGINE = MergeTree ORDER BY (project, day)""",
]


def available() -> bool:
    try:
        import chdb  # noqa: F401
        return True
    except ImportError:
        return False


def _session():
    global _SESSION
    if _SESSION is None:
        from chdb import session as chs
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        _SESSION = chs.Session(str(DB_PATH))
        _SESSION.query("CREATE DATABASE IF NOT EXISTS hindsight")
        _SESSION.query("USE hindsight")
        for ddl in SCHEMA:
            _SESSION.query(ddl)
    return _SESSION


def _param(value: str) -> str:
    """chDB query parameters are read in ClickHouse's escaped text format: escape backslash, newline and tab."""
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace("\t", "\\t")


def _q(sql: str, params: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    res = _session().query(sql, "JSON", params={k: _param(v) for k, v in (params or {}).items()})
    text = res.bytes().decode() if hasattr(res, "bytes") else str(res)
    return json.loads(text)["data"] if text.strip() else []


FINDING_RE = re.compile(r"^\[([+-])\]\s*(\w+):\s*(.*?)(?:\s*\(chat \w+ T\d+\))?$")


def _rows(reviews: Iterable[Dict[str, Any]]):
    revs, finds = [], []
    for r in reviews:
        dims = r["judgment"]["dimensions"]
        st = r.get("day_stats") or {}
        o = overall(r["judgment"])
        revs.append({"key": r["key"], "project": r["project"], "day": r["day"], "origin": r.get("origin", ""),
                     "model": r.get("model") or "", "day_score": None if o is None else round(o * 20),
                     **{d: (dims.get(d) or {}).get("score") for d in DIMENSIONS},
                     "turns": st.get("turns", 0), "lines_changed": st.get("lines_changed", 0),
                     "test_runs": st.get("test_runs", 0), "failed_commands": st.get("failed_commands", 0),
                     "summary": r["judgment"].get("summary", "")})
        for f in r.get("findings") or []:
            m = FINDING_RE.match(f)
            if m:
                msg = m.group(3)
                kind = re.sub(r"\d+", "N", msg.split(":")[0]).strip()  # "test run failed: pytest -q" -> "test run failed"
                finds.append({"key": r["key"], "project": r["project"], "day": r["day"], "positive": int(m.group(1) == "+"),
                              "dimension": m.group(2), "message": msg, "kind": kind})
    return revs, finds


# Fixed statements only; all values travel as query parameters (no SQL built from data).
INSERT_SQL = {
    "reviews": "INSERT INTO reviews SELECT * FROM format(JSONEachRow, {data:String})",
    "findings": "INSERT INTO findings SELECT * FROM format(JSONEachRow, {data:String})",
}


def sync(reviews: List[Dict[str, Any]]) -> int:
    """Mirror the review store into ClickHouse (cheap: skipped when nothing changed)."""
    global _SYNCED
    fingerprint = str(len(reviews)) + "|" + "|".join(f"{r['key']}:{r.get('created', r.get('origin'))}" for r in reviews[-50:])
    with _LOCK:
        if fingerprint == _SYNCED:
            return len(reviews)
        revs, finds = _rows(reviews)
        s = _session()
        s.query("TRUNCATE TABLE reviews")
        s.query("TRUNCATE TABLE findings")
        for table, rows in (("reviews", revs), ("findings", finds)):
            if rows:
                data = "\n".join(json.dumps(x, ensure_ascii=False) for x in rows)
                s.query(INSERT_SQL[table], "CSV", params={"data": _param(data)})
        _SYNCED = fingerprint
    return len(reviews)


# Project filter: an empty list means all projects. Names are joined with ASCII 31 (unit separator).
QUERIES = {
    "weekly": """SELECT toStartOfWeek(day, 1) AS week, round(avg(day_score)) AS day_score,
        round(avg(prompt_craft), 2) AS prompt_craft, round(avg(design), 2) AS design, round(avg(debugging), 2) AS debugging,
        round(avg(verification), 2) AS verification, round(avg(security), 2) AS security, count() AS days
      FROM reviews WHERE (has(splitByChar(char(31), {projects:String}), project) OR {projects:String} = '') GROUP BY week ORDER BY week""",
    "recurring": """SELECT kind, dimension, count() AS times, uniqExact(day) AS days, max(day) AS last_seen
      FROM findings WHERE positive = 0 AND (has(splitByChar(char(31), {projects:String}), project) OR {projects:String} = '') GROUP BY kind, dimension ORDER BY times DESC LIMIT 6""",
    "strengths": """SELECT kind, dimension, count() AS times FROM findings WHERE positive = 1 AND (has(splitByChar(char(31), {projects:String}), project) OR {projects:String} = '')
      GROUP BY kind, dimension ORDER BY times DESC LIMIT 4""",
    "leaderboard": """SELECT project, round(avg(day_score)) AS avg_score, max(day_score) AS best, count() AS days,
        sum(test_runs) AS test_runs, max(day) AS last_day
      FROM reviews WHERE (has(splitByChar(char(31), {projects:String}), project) OR {projects:String} = '') GROUP BY project ORDER BY avg_score DESC""",
    "weekday": """SELECT toDayOfWeek(day) AS dow, dateName('weekday', any(day)) AS weekday, round(avg(day_score)) AS avg_score,
        count() AS days FROM reviews WHERE day_score IS NOT NULL AND (has(splitByChar(char(31), {projects:String}), project) OR {projects:String} = '') GROUP BY dow ORDER BY dow""",
    "testing": """SELECT toStartOfMonth(day) AS month, count() AS days, countIf(test_runs > 0) AS days_with_tests,
        round(100 * countIf(test_runs > 0) / count()) AS pct
      FROM reviews WHERE lines_changed > 0 AND (has(splitByChar(char(31), {projects:String}), project) OR {projects:String} = '') GROUP BY month ORDER BY month""",
}


def insights(reviews: List[Dict[str, Any]], projects: List[str]) -> Dict[str, Any]:
    sync(reviews)
    known = {r["project"] for r in reviews}
    params = {"projects": "\x1f".join(p for p in projects if p in known)}
    out: Dict[str, Any] = {"engine": "chDB (embedded ClickHouse)", "sql": {}}
    with _LOCK:
        for name, sql in QUERIES.items():
            out["sql"][name] = " ".join(sql.split())
            out[name] = _q(sql, params)
    return out


READ_ONLY = re.compile(r"^\s*(SELECT|WITH|SHOW|DESCRIBE|DESC|EXPLAIN)\b", re.I)


def run_sql(sql: str, reviews: List[Dict[str, Any]], fmt: str = "PrettyCompactMonoBlock") -> str:
    """Read-only SQL over your history (for `hindsight sql`)."""
    if not READ_ONLY.match(sql) or ";" in sql.strip().rstrip(";"):
        raise ValueError("only a single SELECT / WITH / SHOW / DESCRIBE statement is allowed")
    sync(reviews)
    with _LOCK:
        res = _session().query(sql.strip().rstrip(";"), fmt)
    return res.bytes().decode() if hasattr(res, "bytes") else str(res)


def run_select(reviews: List[Dict[str, Any]], sql: str) -> List[Dict[str, Any]]:
    """Run a model-written SELECT (already accepted by nl2sql.guard) in read-only mode with row and time caps."""
    sync(reviews)
    capped = sql.strip().rstrip(";") + ("\nSETTINGS readonly = 2, max_result_rows = 200, result_overflow_mode = 'break', "
                                        "max_execution_time = 5")
    with _LOCK:
        return _q(capped)


def query(reviews: List[Dict[str, Any]], sql: str, params: Dict[str, str]) -> List[Dict[str, Any]]:
    """Run one of our fixed, parameterised statements (values only ever travel as parameters)."""
    sync(reviews)
    with _LOCK:
        return _q(sql, params)
