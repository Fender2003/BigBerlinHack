"""Evaluate an Ask-your-history SQL model on the 30 held-out questions by executing its queries (no AI judge).

    .venv/bin/python scripts/eval_sql.py --name sql-tuned --base-url http://127.0.0.1:8082/v1 [--db PATH]

execution match: the model's query runs and returns the reference result: same number of rows, and every reference
row's values appear in the matching predicted row (extra columns and column order are fine; row order only matters
when the reference orders the rows).  Writes runs/sql/<name>.json.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hindsight import analytics, nl2sql, store  # noqa: E402


def norm(v):
    if isinstance(v, float):
        return f"{v:.1f}"
    if isinstance(v, (int,)) or (isinstance(v, str) and v.replace(".", "", 1).isdigit()):
        try:
            return f"{float(v):.1f}"
        except ValueError:
            pass
    return str(v)


def match(ref, pred, ordered):
    if len(ref) != len(pred):
        return False
    R = [sorted(norm(v) for v in r.values()) for r in ref]
    P = [[norm(v) for v in r.values()] for r in pred]
    if not ordered:
        R, P = sorted(R), sorted(P, key=lambda p: sorted(p))
        P = [sorted(p) for p in P]
        # pair rows greedily
        left = list(P)
        for r in R:
            hit = next((p for p in left if all(r.count(x) <= p.count(x) for x in set(r))), None)
            if hit is None:
                return False
            left.remove(hit)
        return True
    return all(all(r.count(x) <= p.count(x) for x in set(r)) for r, p in zip(R, P))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--base-url", default=nl2sql.SQL_URL)
    ap.add_argument("--db", default=None)
    a = ap.parse_args()
    if a.db:
        analytics.DB_PATH = Path(a.db)
    reviews = store.load_reviews()
    analytics.sync(reviews)
    rows = [json.loads(x) for x in open(ROOT / "data" / "sql-upload" / "test.jsonl")]
    out, ok, valid, allowed, secs = [], 0, 0, 0, []
    for i, r in enumerate(rows, 1):
        user, ref_sql = r["messages"][0]["content"], r["messages"][1]["content"]
        t0 = time.time()
        resp = __import__("httpx").post(f"{a.base_url}/chat/completions", timeout=120, json={
            "model": nl2sql.SQL_MODEL, "temperature": 0, "max_tokens": 300,
            "messages": [{"role": "system", "content": nl2sql.TASK}, {"role": "user", "content": user}]})
        secs.append(time.time() - t0)
        pred = nl2sql.clean(resp.json()["choices"][0]["message"]["content"] or "")
        why = nl2sql.guard(pred)
        res, err = None, why
        if not why:
            allowed += 1
            try:
                res = analytics.run_select(reviews, pred)
                valid += 1
            except Exception as exc:  # noqa: BLE001
                err = str(exc).splitlines()[0][:160]
        ref = analytics.run_select(reviews, ref_sql)
        good = res is not None and match(ref, res, "ORDER BY" in ref_sql.upper() and "LIMIT" in ref_sql.upper())
        ok += good
        q = user.split("Question: ", 1)[1]
        print(f"{i:>2}/{len(rows)} {'OK ' if good else 'BAD'} {q}" + (f"  [{err}]" if err else ""))
        out.append({"question": q, "reference": ref_sql, "predicted": pred, "match": good, "error": err})
    n = len(rows)
    metrics = {"n": n, "execution_match": round(ok / n, 3), "runs": round(valid / n, 3), "allowed_by_guard": round(allowed / n, 3),
               "median_seconds": round(sorted(secs)[n // 2], 2)}
    print(json.dumps(metrics))
    d = ROOT / "runs" / "sql"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{a.name}.json").write_text(json.dumps({"name": a.name, "metrics": metrics, "predictions": out}, indent=1))


if __name__ == "__main__":
    main()
