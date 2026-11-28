"""The judge contract: system prompt, JSON schema, parsing and verification of model output.

Nothing the model says is trusted blindly: scores for dimensions not listed under SCORE ONLY are dropped, and
every score/moment must carry a quote copied verbatim from the packet, otherwise it is discarded.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

DIMENSIONS = ["prompt_craft", "design", "debugging", "verification", "security"]
MIN_QUOTE_CHARS = 12

SYSTEM_PROMPT = """You review ONE DAY of a developer's work on ONE project, done together with AI coding agents.
Judge the DEVELOPER's decisions (what they asked for, accepted, questioned, verified, secured), not the agent.
FINDINGS are measured facts: use them as context, never contradict them.

Dimensions, score 1-5 (3 = competent, 2 = noticeable gaps, 4 = clearly good; 1 and 5 only with strong evidence):
- prompt_craft: clear intent, constraints, acceptance criteria, useful context. 1 = agent must guess.
- design: planning, trade-offs, structure the developer steered toward. 1 = fragile design accepted unquestioned.
- debugging: hypothesis-driven, evidence-rich bug handling. 1 = blind "fix it" loops.
- verification: tests/checks that meaningfully cover today's changes. 1 = none or hollow.
- security: awareness of threats relevant to today's changes (secrets, input validation, authz, risky commands).

Rules:
- Score ONLY the dimensions listed in SCORE ONLY. Every other dimension gets score null, reason "", quote "".
- Use null too when the packet does not show enough to judge.
- reason: at most 20 words, concrete.
- quote: 3-25 words copied EXACTLY from the packet (a DEV prompt, AGENT reply, RAN line, finding or code line).
- summary: at most 60 words: what was built today, its state, what still needs attention.
- moments: 0-2 notable developer decisions, kind "strength" or "risk", note at most 18 words, with a quote.

Reply with JSON only:
{"summary": "...", "dimensions": {"prompt_craft": {"score": 1-5 or null, "reason": "...", "quote": "..."},
"design": {...}, "debugging": {...}, "verification": {...}, "security": {...}},
"moments": [{"kind": "strength" or "risk", "note": "...", "quote": "..."}]}"""

_DIM_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["score", "reason", "quote"],
    "properties": {
        "score": {"type": ["integer", "null"], "minimum": 1, "maximum": 5},
        "reason": {"type": "string"},
        "quote": {"type": "string"},
    },
}
RESPONSE_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["summary", "dimensions", "moments"],
    "properties": {
        "summary": {"type": "string"},
        "dimensions": {"type": "object", "additionalProperties": False, "required": DIMENSIONS,
                       "properties": {d: _DIM_SCHEMA for d in DIMENSIONS}},
        "moments": {"type": "array", "maxItems": 2, "items": {
            "type": "object", "additionalProperties": False, "required": ["kind", "note", "quote"],
            "properties": {"kind": {"type": "string", "enum": ["strength", "risk"]},
                           "note": {"type": "string"}, "quote": {"type": "string"}}}},
    },
}


def user_message(packet_text: str) -> str:
    return packet_text


def extract_json(content: str) -> Dict[str, Any]:
    text = re.sub(r"<think>.*?</think>", "", content, flags=re.S).strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object in output")
    return json.loads(text[start:end + 1])


def schema_errors(data: Any) -> List[str]:
    errors: List[str] = []
    if not isinstance(data, dict):
        return ["output is not an object"]
    if not isinstance(data.get("summary"), str):
        errors.append("summary missing")
    dims = data.get("dimensions")
    if not isinstance(dims, dict):
        return errors + ["dimensions missing"]
    for d in DIMENSIONS:
        v = dims.get(d)
        if not isinstance(v, dict):
            errors.append(f"{d} missing")
            continue
        s = v.get("score")
        if s is not None and (not isinstance(s, int) or isinstance(s, bool) or not 1 <= s <= 5):
            errors.append(f"{d}.score invalid")
        if not isinstance(v.get("reason", ""), str) or not isinstance(v.get("quote", ""), str):
            errors.append(f"{d} reason/quote not strings")
    extra = set(dims) - set(DIMENSIONS)
    if extra:
        errors.append(f"unknown dimensions {sorted(extra)}")
    moments = data.get("moments", [])
    if not isinstance(moments, list):
        errors.append("moments not a list")
    return errors


def normalize(text: str) -> str:
    text = text.strip().strip("\"'“”‘’").strip()
    text = re.sub(r"^\.\.\.|\.\.\.$|…", "", text)
    return " ".join(text.lower().split())


def quote_ok(quote: str, packet_text: str) -> bool:
    q = normalize(quote)
    return len(q) >= MIN_QUOTE_CHARS and q in normalize(packet_text)


def verify(data: Dict[str, Any], packet_text: str, allowed: List[str]) -> Dict[str, Any]:
    """Apply the contract. Returns {"judgment": cleaned output, "stats": counters}."""
    stats = {"scored": 0, "kept": 0, "dropped_not_allowed": 0, "dropped_bad_quote": 0,
             "moments": 0, "moments_kept": 0}
    dims_out: Dict[str, Dict[str, Any]] = {}
    for d in DIMENSIONS:
        v = (data.get("dimensions") or {}).get(d) or {}
        score = v.get("score")
        entry = {"score": None, "reason": "", "quote": ""}
        if isinstance(score, int) and not isinstance(score, bool) and 1 <= score <= 5:
            stats["scored"] += 1
            if d not in allowed:
                stats["dropped_not_allowed"] += 1
            elif not quote_ok(str(v.get("quote", "")), packet_text):
                stats["dropped_bad_quote"] += 1
            else:
                stats["kept"] += 1
                entry = {"score": score, "reason": str(v.get("reason", ""))[:200], "quote": str(v["quote"])}
        dims_out[d] = entry
    moments = []
    for m in (data.get("moments") or [])[:2]:
        if not isinstance(m, dict):
            continue
        stats["moments"] += 1
        if m.get("kind") in ("strength", "risk") and quote_ok(str(m.get("quote", "")), packet_text):
            stats["moments_kept"] += 1
            moments.append({"kind": m["kind"], "note": str(m.get("note", ""))[:160], "quote": str(m["quote"])})
    judgment = {"summary": str(data.get("summary", ""))[:600], "dimensions": dims_out, "moments": moments}
    return {"judgment": judgment, "stats": stats}


def scores(judgment: Optional[Dict[str, Any]]) -> Dict[str, Optional[int]]:
    dims = (judgment or {}).get("dimensions") or {}
    return {d: (dims.get(d) or {}).get("score") for d in DIMENSIONS}
