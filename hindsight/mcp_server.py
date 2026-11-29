"""Hindsight as an MCP server: your coding agent can check how *you* are working, ask about your history and pull
agent rules, all offline on this machine.

    hindsight mcp            # stdio transport (what Claude Code, Codex, Cursor, … launch)

Protocol: Model Context Protocol over stdio, newline-delimited JSON-RPC 2.0 (initialize, tools/list, tools/call,
ping). Standard library only. Tools return Markdown (the agent shows it) plus a link to the local dashboard.
The project defaults to the folder the agent was started in, i.e. the same name Hindsight files your sessions under.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import date
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import store
from .schema import DIMENSIONS

PROTOCOL_VERSIONS = ["2025-06-18", "2025-03-26", "2024-11-05"]
DASHBOARD = "http://127.0.0.1:8765"
LABEL = {"prompt_craft": "Prompt craft", "design": "Design", "debugging": "Debugging",
         "verification": "Verification", "security": "Security"}


def _version() -> str:
    try:
        from importlib.metadata import version
        return version("hindsight")
    except Exception:  # noqa: BLE001 - not installed as a package
        return "0.0.0"


def _project(arg: Optional[str]) -> str:
    return (arg or "").strip() or os.environ.get("HINDSIGHT_PROJECT") or Path.cwd().name


def _score(j: Dict[str, Any]) -> Optional[int]:
    o = store.overall(j)
    return None if o is None else round(o * 20)


def _review_md(r: Dict[str, Any]) -> str:
    j = r["judgment"]
    lines = [f"## Hindsight · {r['project']} · {r['day']} · day score {_score(j) if _score(j) is not None else '–'}/100", "",
             j.get("summary", ""), ""]
    for d in DIMENSIONS:
        v = (j.get("dimensions") or {}).get(d) or {}
        if v.get("score") is None:
            lines.append(f"- **{LABEL[d]}**: not scored (no evidence that day)")
        else:
            lines.append(f"- **{LABEL[d]} {v['score']}/5**: {v.get('reason', '')}  \n  > “{v.get('quote', '')}”")
    minus = [f for f in r.get("findings") or [] if f.startswith("[-]")][:5]
    plus = [f for f in r.get("findings") or [] if f.startswith("[+]")][:5]
    if minus:
        lines += ["", "**Holding it back**"] + [f"- {f[4:]}" for f in minus]
    if plus:
        lines += ["", "**Going well**"] + [f"- {f[4:]}" for f in plus]
    lines += ["", f"Dashboard: {DASHBOARD}/#/"]
    return "\n".join(lines)


# ------------------------------------------------------------------------------------------------ tools

def tool_today(args: Dict[str, Any]) -> str:
    """Latest stored review for the project (no model call)."""
    project = _project(args.get("project"))
    rs = [r for r in store.load_reviews() if r["project"] == project]
    if not rs:
        return (f"No Hindsight review stored for project `{project}` yet. Run the `hindsight_review` tool "
                f"(local model, ~20-40 s) or `hindsight review --project {project}`.")
    return _review_md(sorted(rs, key=lambda r: r["day"])[-1])


def tool_check(args: Dict[str, Any]) -> str:
    """Rule findings for today's session so far: instant, no model. Good before saying a task is done."""
    from .ingest import find_day, group_days, load_chats
    from .packet import build
    project = _project(args.get("project"))
    day = find_day(group_days(load_chats()), project, date.today())
    if day is None:
        return f"No agent session for `{project}` today yet."
    p = build(day)
    minus = [f.line()[6:] for f in p.findings if f.polarity < 0]   # line() = "- [-] area: message"
    plus = [f.line()[6:] for f in p.findings if f.polarity > 0]
    stats = next((ln for ln in p.text.splitlines() if ln.startswith("PROJECT:")), "")
    out = [f"## Hindsight check · {project} · today", "", stats.replace("PROJECT: ", "").strip(), ""]
    out += ["**Fix before you finish**"] + ([f"- {m}" for m in minus] or ["- nothing flagged"])
    out += ["", "**Good so far**"] + ([f"- {m}" for m in plus] or ["- nothing yet"])
    out += ["", f"Areas with evidence today: {', '.join(LABEL[a] for a in p.allowed) or 'none'}."]
    return "\n".join(out)


def tool_review(args: Dict[str, Any]) -> str:
    """Review a project-day with the local fine-tuned model and save it (20-40 s)."""
    from . import llm
    from .cli import review_day
    from .ingest import find_day, group_days, load_chats
    project = _project(args.get("project"))
    d = date.fromisoformat(args["day"]) if args.get("day") else None
    day = find_day(group_days(load_chats()), project, d)
    if day is None:
        return f"No session for `{project}`{' on ' + args['day'] if args.get('day') else ''} on this machine."
    try:
        _, reply, _, _, rec = review_day(day, llm.local(), save=True)
    except Exception as exc:  # noqa: BLE001 - model not running etc.
        return (f"Review failed: {exc.__class__.__name__}: {str(exc)[:200]}. Is the local reviewer running? "
                "Start it with `hindsight model 4b` (or `2b`).")
    return _review_md(rec) + f"\n\n_Reviewed in {reply.seconds:.0f} s by the local model._"


def tool_ask(args: Dict[str, Any]) -> str:
    """Question about your history -> SQL model -> read-only ClickHouse, with fallbacks."""
    from . import analytics, coach, history_qa, nl2sql
    question = str(args.get("question", "")).strip()[:300]
    if not question:
        return "Ask a question, e.g. `which project did I break the most commands in?`"
    reviews = store.load_reviews()
    if analytics.available():
        # Own ClickHouse copy: the dashboard process holds data/hindsight.chdb.
        analytics.DB_PATH = Path.home() / ".hindsight" / "mcp.chdb"
        try:
            nl = nl2sql.ask(question, reviews)
        except Exception:  # noqa: BLE001
            nl = None
        if nl and "answer" in nl:
            rows = nl["rows"][:15]
            table = ""
            if len(rows) > 1:
                cols = nl["columns"]
                table = "\n\n| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n" + \
                        "\n".join("| " + " | ".join(str(r.get(c, "")) for c in cols) + " |" for r in rows)
            return f"{nl['answer']}{table}\n\n```sql\n{nl['sql']}\n```\n_Answered by the local SQL model + ClickHouse._"
        try:
            hit = history_qa.answer(question, reviews, [])
        except Exception:  # noqa: BLE001
            hit = None
        if hit:
            return f"{hit['answer']}\n\n```sql\n{' '.join(hit['sql'].split())}\n```"
    return coach.answer(question, reviews)


def tool_rules(args: Dict[str, Any]) -> str:
    """Agent rules from the project's recurring mistakes (text to put in CLAUDE.md / AGENTS.md)."""
    from . import agent_rules
    project = _project(args.get("project"))
    d = agent_rules.for_project(project, store.load_reviews())
    if not d.get("rules"):
        return f"No recurring mistakes in `{project}`'s recent days: nothing to add."
    body = "\n".join(f"- {r['rule']}  _({r['principle']}, seen on {r['days']} day(s))_" for r in d["rules"])
    return (f"## Suggested agent rules for {project}\n\n{body}\n\nAdd them to the project's CLAUDE.md / AGENTS.md "
            f"(`hindsight rules --project <name> --apply`) or from the dashboard.")


def tool_principles(args: Dict[str, Any]) -> str:
    """The rubric Hindsight judges against, for self-checks."""
    from .schema import PRINCIPLES, SOURCES
    out = ["## How Hindsight judges a day (1-5 per area)", ""]
    for d in DIMENSIONS:
        out.append(f"- **{LABEL[d]}**: " + " · ".join(PRINCIPLES[d]))
    out += ["", "Sources: " + ", ".join(SOURCES)]
    return "\n".join(out)


_P = {"type": "string", "description": "Project folder name; defaults to the folder the agent runs in."}
TOOLS: List[Dict[str, Any]] = [
    {"name": "hindsight_check", "fn": tool_check,
     "description": "Instant, offline check of how the developer is working with you today in this project: rule "
                    "findings so far (huge edits, no tests, vague prompts, pasted secrets, risky commands, and the "
                    "good habits). Call before saying a task is done.",
     "inputSchema": {"type": "object", "properties": {"project": _P}}},
    {"name": "hindsight_today", "description": "The latest stored Hindsight review for this project: day score, the five "
     "areas with principle and quote, what is holding the score back and what is going well. No model call.",
     "fn": tool_today, "inputSchema": {"type": "object", "properties": {"project": _P}}},
    {"name": "hindsight_review", "description": "Review a project-day now with the local fine-tuned model (20-40 s) "
     "and save it. Needs the local reviewer running (`hindsight model 4b`).", "fn": tool_review,
     "inputSchema": {"type": "object", "properties": {"project": _P, "day": {"type": "string", "description": "YYYY-MM-DD; default: latest"}}}},
    {"name": "hindsight_ask", "description": "Answer a question about the developer's coding history (scores, "
     "habits, mistakes, tests, projects, trends) with the local SQL model over ClickHouse. Read-only.",
     "fn": tool_ask, "inputSchema": {"type": "object", "properties": {"question": {"type": "string"}}, "required": ["question"]}},
    {"name": "hindsight_rules", "description": "Suggested agent rules for this project, built from the developer's "
     "recurring mistakes, ready for CLAUDE.md / AGENTS.md.", "fn": tool_rules,
     "inputSchema": {"type": "object", "properties": {"project": _P}}},
    {"name": "hindsight_principles", "description": "The engineering principles Hindsight scores against (prompt "
     "craft, design, debugging, verification, security).", "fn": tool_principles,
     "inputSchema": {"type": "object", "properties": {}}},
]
_BY_NAME: Dict[str, Callable[[Dict[str, Any]], str]] = {t["name"]: t["fn"] for t in TOOLS}


# ------------------------------------------------------------------------------------------------ protocol

def handle(msg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """One JSON-RPC message in, one response out (None for notifications)."""
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if mid is None:
        return None  # notifications (initialized, cancelled, …)
    ok = lambda result: {"jsonrpc": "2.0", "id": mid, "result": result}  # noqa: E731
    if method == "initialize":
        asked = params.get("protocolVersion")
        return ok({"protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                   "capabilities": {"tools": {"listChanged": False}},
                   "serverInfo": {"name": "hindsight", "title": "Hindsight", "version": _version()},
                   "instructions": "Hindsight reviews how the developer works with coding agents, offline. Use "
                                   "hindsight_check before finishing a task, hindsight_ask for questions about their "
                                   "history, hindsight_rules to propose CLAUDE.md rules."})
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": [{k: v for k, v in t.items() if k != "fn"} for t in TOOLS]})
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        fn = _BY_NAME.get(name)
        if fn is None:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": f"unknown tool {name}"}}
        try:
            return ok({"content": [{"type": "text", "text": fn(args)}], "isError": False})
        except Exception as exc:  # noqa: BLE001 - tool errors are results, not protocol errors
            return ok({"content": [{"type": "text", "text": f"{exc.__class__.__name__}: {str(exc)[:300]}"}], "isError": True})
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}


def serve(stdin=None, stdout=None) -> None:
    """stdio loop. Anything else the process prints goes to stderr so stdout stays pure JSON-RPC."""
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    real_out, sys.stdout = stdout, sys.stderr
    try:
        for line in stdin:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
            else:
                resp = handle(msg) if isinstance(msg, dict) else None
            if resp is not None:
                real_out.write(json.dumps(resp, ensure_ascii=False) + "\n")
                real_out.flush()
    finally:
        sys.stdout = real_out


if __name__ == "__main__":
    serve()
