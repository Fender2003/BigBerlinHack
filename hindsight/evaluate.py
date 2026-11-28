"""Held-out evaluation: run a model on held-out packets and compare with the teacher's gold labels.

Metrics are all deterministic (no LLM judge needed), so the comparison runs offline:
- json_ok / schema_ok: parseable JSON object that matches the contract shape
- kept_rate: share of scores the model emitted that survive the contract (allowed dimension + verbatim quote)
- quote_ok: share of emitted scores/moments whose quote is verbatim in the packet
- coverage: share of gold-scored dimensions the model also scored (after the contract)
- within1 / exact / mae: score agreement with the teacher on dimensions both scored
- false_scores: scores on dimensions the teacher left null (after the contract)
"""
from __future__ import annotations

import json
import statistics
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List

from . import safe_io
from .llm import ChatClient
from .schema import DIMENSIONS, extract_json, schema_errors, scores, verify


def run(client: ChatClient, rows: List[Dict[str, Any]], workers: int = 1) -> List[Dict[str, Any]]:
    def one(row):
        rec: Dict[str, Any] = {"key": row["key"], "source": row.get("source", "local")}
        try:
            reply = client.judge(row["packet"])
        except Exception as exc:  # noqa: BLE001
            return {**rec, "error": f"call failed: {exc}", "json_ok": False, "schema_ok": False}
        rec.update(raw=reply.content, seconds=round(reply.seconds, 2), tokens_out=reply.tokens_out)
        try:
            data = extract_json(reply.content)
        except (ValueError, json.JSONDecodeError) as exc:
            return {**rec, "error": f"bad json: {exc}", "json_ok": False, "schema_ok": False}
        errors = schema_errors(data)
        checked = verify(data, row["packet"], row["allowed"])
        return {**rec, "json_ok": True, "schema_ok": not errors, "schema_errors": errors,
                "judgment": checked["judgment"], "stats": checked["stats"]}

    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(one, rows))


def metrics(rows: List[Dict[str, Any]], preds: List[Dict[str, Any]]) -> Dict[str, Any]:
    gold = {r["key"]: scores(r["label"]) for r in rows}
    n = len(preds)
    agg = {"scored": 0, "kept": 0, "bad_quote": 0, "not_allowed": 0, "moments": 0, "moments_kept": 0}
    diffs: List[int] = []
    gold_scored = covered = false_scores = 0
    per_dim: Dict[str, List[int]] = {d: [] for d in DIMENSIONS}
    for p in preds:
        st = p.get("stats") or {}
        agg["scored"] += st.get("scored", 0)
        agg["kept"] += st.get("kept", 0)
        agg["bad_quote"] += st.get("dropped_bad_quote", 0)
        agg["not_allowed"] += st.get("dropped_not_allowed", 0)
        agg["moments"] += st.get("moments", 0)
        agg["moments_kept"] += st.get("moments_kept", 0)
        pred_scores = scores(p.get("judgment"))
        for d in DIMENSIONS:
            g, s = gold[p["key"]].get(d), pred_scores.get(d)
            if g is not None:
                gold_scored += 1
                if s is not None:
                    covered += 1
                    diffs.append(abs(g - s))
                    per_dim[d].append(abs(g - s))
            elif s is not None:
                false_scores += 1
    quote_total = agg["scored"] - agg["not_allowed"] + agg["moments"]
    quote_good = agg["kept"] + agg["moments_kept"]
    lat = [p["seconds"] for p in preds if "seconds" in p]
    ratio = lambda a, b: round(a / b, 3) if b else None  # noqa: E731
    return {
        "n": n,
        "json_ok": ratio(sum(p.get("json_ok", False) for p in preds), n),
        "schema_ok": ratio(sum(p.get("schema_ok", False) for p in preds), n),
        "kept_rate": ratio(agg["kept"], agg["scored"]),
        "quote_ok": ratio(quote_good, quote_total),
        "not_allowed_scores": agg["not_allowed"],
        "coverage": ratio(covered, gold_scored),
        "exact": ratio(sum(d == 0 for d in diffs), len(diffs)),
        "within1": ratio(sum(d <= 1 for d in diffs), len(diffs)),
        "mae": round(statistics.mean(diffs), 3) if diffs else None,
        "false_scores": false_scores,
        "per_dim_within1": {d: ratio(sum(x <= 1 for x in v), len(v)) for d, v in per_dim.items()},
        "median_seconds": round(statistics.median(lat), 2) if lat else None,
        # One headline number: share of gold-scored dimensions reproduced, grounded, and within 1 point.
        "useful_score_rate": ratio(sum(d <= 1 for d in diffs), gold_scored),
    }


def table(results: Dict[str, Dict[str, Any]]) -> str:
    cols = ["n", "json_ok", "schema_ok", "quote_ok", "kept_rate", "coverage", "within1", "exact", "mae",
            "false_scores", "useful_score_rate", "median_seconds"]
    names = list(results)
    width = max(len(c) for c in cols) + 2
    lines = ["metric".ljust(width) + "".join(n[:16].rjust(18) for n in names)]
    for c in cols:
        lines.append(c.ljust(width) + "".join(str(results[n].get(c)).rjust(18) for n in names))
    return "\n".join(lines)


def score_outputs(rows: List[Dict[str, Any]], outputs: Dict[str, str]) -> List[Dict[str, Any]]:
    """Score raw model outputs (key -> text) that were produced elsewhere, e.g. distil's prediction files."""
    preds = []
    for row in rows:
        rec: Dict[str, Any] = {"key": row["key"], "source": row.get("source", "local")}
        if row["key"] not in outputs:
            continue
        content = outputs[row["key"]]
        rec["raw"] = content
        try:
            data = extract_json(content)
        except (ValueError, json.JSONDecodeError) as exc:
            preds.append({**rec, "error": f"bad json: {exc}", "json_ok": False, "schema_ok": False})
            continue
        errors = schema_errors(data)
        checked = verify(data, row["packet"], row["allowed"])
        preds.append({**rec, "json_ok": True, "schema_ok": not errors, "schema_errors": errors,
                      "judgment": checked["judgment"], "stats": checked["stats"]})
    return preds


def distil_outputs(path: str, rows: List[Dict[str, Any]]) -> Dict[str, str]:
    """Read a distil predictions JSONL and map each prediction to the held-out row whose packet it was given."""
    by_packet = {row["packet"].strip(): row["key"] for row in rows}
    out: Dict[str, str] = {}
    for line in safe_io.iter_lines(path, suffixes={".out", ".jsonl", ".json"}):
        if not line.strip():
            continue
        rec = json.loads(line)
        user = next((m.get("content", "") for m in rec.get("prompt", []) if m.get("role") == "user"), "")
        key = by_packet.get(str(user).strip())
        if key:
            out[key] = (rec.get("prediction") or {}).get("content") or ""
    return out
