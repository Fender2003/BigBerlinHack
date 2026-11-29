"""hindsight CLI.

Data + training:   packets, synth, label, export, job-description
Evaluation:        eval, compare
Offline use:       days, review, today, serve, sql, rules, digest
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from . import dataset, evaluate, llm, safe_io, store
from .ingest import find_day, group_days, load_chats
from .packet import build
from .schema import DIMENSIONS, extract_json, schema_errors, verify

ROOT = Path(__file__).resolve().parent.parent


def cmd_packets(a):
    days = group_days(load_chats(a.providers.split(",")))
    rows = []
    for d in days:
        turns = sum(len(c.turns) for c in d.chats)
        if turns < a.min_turns:
            continue
        p = build(d)
        rows.append({"key": p.key, "source": "local", "packet": p.text, "allowed": p.allowed})
    n = dataset.write_jsonl(Path(a.out), rows)
    print(f"wrote {n} packets ({len(days)} project-days found) -> {a.out}")


def cmd_synth(a):
    rows = dataset.synthesize(llm.synth_teacher(), a.n, seed=a.seed, workers=a.workers)
    print(f"wrote {dataset.write_jsonl(Path(a.out), rows)} synthetic packets -> {a.out}")


def cmd_label(a):
    rows = []
    for path in a.inputs:
        rows.extend(dataset.read_jsonl(Path(path)))
    if a.limit:
        rows = rows[: a.limit]
    labeled = dataset.label(llm.teacher(), rows, workers=a.workers)
    kept = sum(r["label_stats"]["kept"] for r in labeled)
    scored = sum(r["label_stats"]["scored"] for r in labeled)
    print(f"labeled {len(labeled)}/{len(rows)} packets; teacher scores kept by contract: {kept}/{scored}")
    dataset.write_jsonl(Path(a.out), labeled)


def cmd_export(a):
    rows = dataset.read_jsonl(Path(a.input))
    rows = [r for r in rows if any(v["score"] is not None for v in r["label"]["dimensions"].values())]
    counts = dataset.export_distil(rows, Path(a.out), a.test_frac, ROOT / "distil")
    print(f"distil dataset -> {a.out}: {counts}  (+ heldout.jsonl for `hindsight eval`)")


def cmd_job(a):
    safe_io.write_text(a.out, json.dumps(dataset.job_description(), indent=2) + "\n")
    print(f"wrote {a.out}")


def cmd_eval(a):
    rows = dataset.read_jsonl(Path(a.heldout))
    if a.limit:
        rows = rows[: a.limit]
    client = llm.teacher() if a.teacher else llm.local(a.model, a.base_url)
    # Resumable: every finished day is appended to runs/<name>.partial.jsonl; a re-run skips days already done
    # (except failed calls), so a process killed on a low-memory Mac loses nothing.
    partial = Path(f"runs/{a.name}.partial.jsonl")
    done = {p["key"]: p for p in (safe_io.read_jsonl(partial) if partial.exists() else [])
            if "call failed" not in (p.get("error") or "")}
    todo = [r for r in rows if r["key"] not in done]
    if done:
        print(f"resuming: {len(done)} day(s) already done, {len(todo)} to go")
    for i, row in enumerate(todo, 1):
        pred = evaluate.run(client, [row], workers=1)[0]
        safe_io.append_line(partial, json.dumps(pred, ensure_ascii=False))
        done[row["key"]] = pred
        print(f"  {i}/{len(todo)} {row['key']}: {'ok' if pred.get('json_ok') else pred.get('error', 'invalid')[:60]}", flush=True)
    preds = [done[r["key"]] for r in rows if r["key"] in done]
    result = evaluate.metrics(rows, preds)
    out = Path(a.out or f"runs/{a.name}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    safe_io.write_text(out, json.dumps({"name": a.name, "model": client.model, "metrics": result, "predictions": preds}, indent=1))
    print(json.dumps(result, indent=2))
    print(f"saved -> {out}")


def cmd_score_file(a):
    rows = dataset.read_jsonl(Path(a.heldout))
    outputs = evaluate.distil_outputs(a.predictions, rows)
    rows = [r for r in rows if r["key"] in outputs]
    preds = evaluate.score_outputs(rows, outputs)
    result = evaluate.metrics(rows, preds)
    out = Path(a.out or f"runs/{a.name}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    safe_io.write_text(out, json.dumps({"name": a.name, "model": a.model or "distil predictions", "metrics": result,
                               "predictions": preds}, indent=1))
    print(json.dumps({k: result[k] for k in ("n", "json_ok", "schema_ok", "quote_ok", "coverage", "within1", "mae",
                                             "false_scores", "useful_score_rate")}, indent=2))
    print(f"saved -> {out}")


def cmd_compare(a):
    results = {}
    for path in a.runs:
        data = json.loads(safe_io.read_text(path))
        results[data["name"]] = data["metrics"]
    print(evaluate.table(results))


def cmd_days(a):
    for d in group_days(load_chats())[-a.last:]:
        turns = sum(len(c.turns) for c in d.chats)
        print(f"{d.day}  {d.project:<32} chats={len(d.chats)} turns={turns}")


def render(judgment, packet_key: str) -> str:
    out = [f"\n== Hindsight review: {packet_key} ==", judgment["summary"], ""]
    for d in DIMENSIONS:
        v = judgment["dimensions"][d]
        if v["score"] is None:
            out.append(f"  {d:<13} -")
        else:
            out.append(f"  {d:<13} {'#' * v['score']}{'.' * (5 - v['score'])} {v['score']}/5  {v['reason']}")
            out.append(f"  {'':<13} \"{v['quote']}\"")
    for m in judgment["moments"]:
        out.append(f"  {'+' if m['kind'] == 'strength' else '!'} {m['note']}  \"{m['quote']}\"")
    return "\n".join(out)


def _model_label(client, reported: str) -> str:
    """Which reviewer wrote this (kept in the store, not shown): the local server only says 'default_model', so ask
    which profile (2B / 4B) is serving 127.0.0.1:8080 right now."""
    url = str(getattr(client, "base_url", "") or "")
    if ":8080" in url or not url:
        from . import local_models
        size = local_models.running()
        if size in local_models.PROFILES:
            return f"hindsight-{size} ({local_models.PROFILES[size]['label']})"
    return reported


def review_day(day, client, show_packet=False, save=True):
    packet = build(day)
    if show_packet:
        print(packet.text)
    reply = client.judge(packet.text)
    data = extract_json(reply.content)
    errors = schema_errors(data)
    checked = verify(data, packet.text, packet.allowed)
    rec = None
    if save:
        rec = store.save_review(packet.key, checked["judgment"], checked["stats"], _model_label(client, reply.model), reply.seconds,
                                [f.line()[2:] for f in packet.findings], packet.allowed, packet=packet.text)
    return packet, reply, checked, errors, rec


def cmd_review(a):
    days = group_days(load_chats())
    if a.all or a.last:
        todo = days[-a.last:] if a.last else days
        todo = [d for d in todo if sum(len(c.turns) for c in d.chats) >= 2]
    else:
        day = find_day(days, a.project, date.fromisoformat(a.day) if a.day else None)
        if day is None:
            sys.exit("no matching project-day; see `hindsight days`")
        todo = [day]
    client = llm.local(a.model, a.base_url)
    for day in todo:
        try:
            packet, reply, checked, errors, _ = review_day(day, client, a.show_packet, save=not a.no_save)
        except Exception as exc:  # noqa: BLE001 - one bad day should not stop a batch
            print(f"{day.key}: failed ({exc})")
            continue
        if a.json:
            print(json.dumps({"key": packet.key, **checked}, ensure_ascii=False))
            continue
        print(render(checked["judgment"], packet.key))
        print(f"\n({reply.seconds:.1f}s on {reply.model}; contract: {checked['stats']}"
              + (f"; schema issues: {errors}" if errors else "") + ")")


def cmd_today(a):
    """Today's stored reviews (no model call); the VS Code extension uses this when the server is not running."""
    from .server import today
    print(json.dumps(today(store.load_reviews(), a.project, store.load_settings()), ensure_ascii=False))


def cmd_distil_metrics(a):
    """Fetch distil labs' own judge scores (base vs fine-tuned SLM, and teacher evaluations) into runs/distil.json."""
    import re
    import shutil
    import subprocess  # nosec B404 - fixed argv to the distil CLI, no shell, UUID-validated ids
    distil_bin = shutil.which("distil")
    if not distil_bin:
        sys.exit("distil CLI not found")
    uuid = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
    for i in a.slm + a.teacher:
        if not uuid.match(i):
            sys.exit(f"not a distil id: {i!r}")
    out = Path(a.out)
    try:
        data = json.loads(safe_io.read_text(out))
    except (OSError, ValueError):
        data = {"entries": []}
    def fetch(args):
        res = subprocess.run([distil_bin, *args, "--output", "json"], capture_output=True, text=True,  # nosec B603
                             timeout=120, shell=False)
        if res.returncode:
            sys.exit(f"distil {' '.join(args)} failed: {res.stderr.strip()[:200]}")
        return json.loads(res.stdout)
    entries = [e for e in data["entries"] if e.get("id") not in set(a.slm + a.teacher)]
    for sid in a.slm:
        m = fetch(["slm", "metrics", sid])
        for kind, key in (("base", "base_model_performance"), ("tuned", "tuned_model_performance")):
            if key in m:
                entries.append({"id": sid, "kind": kind, "label": f"{a.label} · {'base' if kind == 'base' else 'fine-tuned'}",
                                "test_set": a.test_set, **m[key]})
    for tid in a.teacher:
        m = fetch(["teacher-evaluation", "metrics", tid])
        entries.append({"id": tid, "kind": "teacher", "label": f"GLM-5.3 teacher ({tid[:8]})", "test_set": a.test_set,
                        **m.get("teacher_performance", {})})
    safe_io.write_text(out, json.dumps({"entries": entries}, indent=1))
    for e in entries:
        print(f"{e['label']:<45} judge {e.get('llm-as-a-judge', 0):.3f}  ref-free {e.get('llm-as-a-judge-reference-free', 0):.3f}  ({e['test_set']})")


def cmd_lock(a):
    """Two-factor lock for the dashboard: password + SMS code via Vonage Verify."""
    import getpass
    import os
    from . import auth
    cfg = auth.load()
    if a.action == "setup":
        pw = getpass.getpass("New dashboard password (min 10 characters): ")
        if len(pw) < 10 or pw != getpass.getpass("Repeat password: "):
            sys.exit("passwords must match and be at least 10 characters")
        phone = auth.normalize_phone(a.phone or input("Phone number for codes (international, e.g. +49 151 2345678): "))
        cfg.update({"password": auth.hash_password(pw), "phone": phone, "enabled": True})
        auth.save(cfg)
        missing = [k for k in ("VONAGE_API_KEY", "VONAGE_API_SECRET") if not os.environ.get(k)]
        print(f"2-step lock is ON for the dashboard (codes go to {auth.masked(phone)}).")
        if missing:
            print(f"Add {', '.join(missing)} to .env (from dashboard.nexmo.com), then restart `hindsight serve`.")
    elif a.action in ("on", "off"):
        if a.action == "on" and not (cfg.get("password") and cfg.get("phone")):
            sys.exit("run `hindsight lock setup` first")
        cfg["enabled"] = a.action == "on"
        auth.save(cfg)
        print(f"2-step lock is {a.action.upper()}.")
    else:
        print(f"2-step lock: {'ON' if auth.enabled() else 'off'}"
              + (f", codes to {auth.masked(cfg['phone'])}" if cfg.get("phone") else "")
              + ("" if os.environ.get("VONAGE_API_KEY") else "; VONAGE_API_KEY missing in .env"))


def cmd_model(a):
    """Switch the local reviewer between the fine-tuned 2B and 4B (one server on 127.0.0.1:8080)."""
    from . import local_models
    if a.size in ("2b", "4b"):
        if not a.json:
            print(f"switching to {local_models.PROFILES[a.size]['label']} ...")
        try:
            st = local_models.switch(a.size)
        except ValueError as exc:
            raise SystemExit(f"hindsight model: {exc}")
    else:
        st = local_models.status()
    if a.json:
        print(json.dumps(st))
        return
    for k, v in st["options"].items():
        mark = "●" if st["active"] == k else "○"
        print(f" {mark} {k}: {v['label']} · {v['ram']} · {v['speed']} · {v['note']}{'' if v['installed'] else ' (not installed)'}")
    if st["active"] is None:
        print("   no model server running: `hindsight model 4b` starts one")


def cmd_speak(a):
    """Gradium text-to-speech into a WAV file (used by the VS Code extension to read an answer aloud)."""
    from . import voice
    if not voice.enabled():
        sys.exit("GRADIUM_API_KEY is not set")
    out = safe_io.check(a.out, write=True, suffixes={".wav"})
    out.write_bytes(voice.speak(a.text))
    print(out)


def cmd_ask(a):
    """Answer a question about your history: the fine-tuned SQL model (if running), else fixed ClickHouse queries,
    else the rule-based coach. Offline."""
    from . import analytics, coach
    from .server import selected_projects
    reviews = store.load_reviews()
    chosen = selected_projects(reviews, store.load_settings())
    pool = [r for r in reviews if r["project"] in set(chosen)] or reviews
    out = None
    if analytics.available():
        from . import history_qa, nl2sql
        try:
            nl = nl2sql.ask(a.question, reviews)  # the fine-tuned SQL model on :8082, over all your history
        except Exception:  # noqa: BLE001 - analytics DB busy -> templates / coach
            nl = None
        if nl and "answer" in nl:
            out = {**nl, "engine": "fine-tuned SQL model + ClickHouse"}
            if not a.json and nl["rows"] and len(nl["rows"]) > 1:
                out["answer"] += "\n" + "\n".join("  " + " | ".join(str(v) for v in r.values()) for r in nl["rows"][:15])
            print(json.dumps(out) if a.json else out["answer"] + f"\n\nSQL: {out['sql']}")
            return
        try:
            hit = history_qa.answer(a.question, pool, chosen)
        except Exception:  # noqa: BLE001 - analytics DB busy -> coach answer
            hit = None
        if hit:
            out = {"answer": hit["answer"], "sql": " ".join(hit["sql"].split()), "engine": "ClickHouse (chDB)"}
    out = out or {"answer": coach.answer(a.question, pool)}
    print(json.dumps(out) if a.json else out["answer"] + (f"\n\nSQL: {out['sql']}" if out.get("sql") else ""))


def cmd_digest(a):
    from . import digest
    from .server import selected_projects
    reviews = store.load_reviews()
    chosen = set(a.projects.split(",")) if a.projects else set(selected_projects(reviews, store.load_settings()))
    d = digest.weekly([r for r in reviews if r["project"] in chosen] or reviews)
    print(json.dumps({**d, "markdown": digest.markdown(d), "script": digest.script(d)}) if a.json else digest.markdown(d))


def cmd_rules(a):
    from . import agent_rules
    reviews = store.load_reviews()
    project = a.project or (reviews[-1]["project"] if reviews else None)
    if not project:
        sys.exit("no reviews yet")
    info = agent_rules.for_project(project, reviews)
    if a.json:
        print(json.dumps(info))
        return
    if not info["rules"]:
        print(f"No recurring problems in {project}'s recent days: nothing to suggest.")
        return
    filename = a.file or info["files"][0]
    print(f"Suggested working agreements for {project} ({filename} in {info['root'] or '?'}):\n")
    for r in info["rules"]:
        print(f"  - [{r['principle']}, seen on {r['days']} day(s)] {r['rule']}")
    if a.apply:
        chosen = [info["rules"][i]["rule"] for i in a.only if 0 <= i < len(info["rules"])] if a.only else [r["rule"] for r in info["rules"]]
        path = agent_rules.apply_for_project(project, filename, chosen, reviews)
        print(f"\nwritten -> {path}")
    else:
        print(f"\nAdd them with: hindsight rules --project {project} --file {filename} --apply")


def cmd_sql(a):
    from . import analytics
    if not analytics.available():
        sys.exit("chDB is not installed: uv pip install chdb")
    try:
        print(analytics.run_sql(a.query, store.load_reviews()))
    except ValueError as exc:
        sys.exit(str(exc))


def cmd_mcp(a):
    """Hindsight as an MCP server over stdio, for Claude Code, Codex, Cursor and other agents."""
    from .mcp_server import serve as mcp_serve
    mcp_serve()


def cmd_serve(a):
    from . import local_models
    from .server import serve
    if not a.no_sql_model and local_models.ensure_sql_model():
        print("Ask-your-history SQL model on 127.0.0.1:8082")
    serve(a.host, a.port)


def main(argv=None):
    llm.load_env(str(ROOT / ".env"))
    p = argparse.ArgumentParser(prog="hindsight")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("packets", help="build redacted packets from your local Claude Code / Codex sessions")
    s.add_argument("--out", default="data/local/packets.jsonl")
    s.add_argument("--providers", default="claude,codex")
    s.add_argument("--min-turns", type=int, default=2)
    s.set_defaults(fn=cmd_packets)

    s = sub.add_parser("synth", help="generate fictional developer-day packets with the teacher model")
    s.add_argument("--n", type=int, default=80)
    s.add_argument("--seed", type=int, default=7)
    s.add_argument("--workers", type=int, default=4)
    s.add_argument("--out", default="data/synthetic/packets.jsonl")
    s.set_defaults(fn=cmd_synth)

    s = sub.add_parser("label", help="label packets with the teacher model (gold answers)")
    s.add_argument("inputs", nargs="+")
    s.add_argument("--out", default="data/labeled.jsonl")
    s.add_argument("--limit", type=int, default=0)
    s.add_argument("--workers", type=int, default=4)
    s.set_defaults(fn=cmd_label)

    s = sub.add_parser("export", help="write distil labs train/test JSONL + config into one upload folder")
    s.add_argument("--input", default="data/labeled.jsonl")
    s.add_argument("--out", default="data/distil-upload")
    s.add_argument("--test-frac", type=float, default=0.35)
    s.set_defaults(fn=cmd_export)

    s = sub.add_parser("job-description", help="regenerate distil/job_description.json from the code contract")
    s.add_argument("--out", default=str(ROOT / "distil" / "job_description.json"))
    s.set_defaults(fn=cmd_job)

    s = sub.add_parser("eval", help="run a model on the held-out set and score it against the teacher")
    s.add_argument("--heldout", default="data/distil-upload/heldout.jsonl")
    s.add_argument("--name", required=True, help="label for this run, e.g. base-2b or hindsight-2b")
    s.add_argument("--model")
    s.add_argument("--base-url")
    s.add_argument("--teacher", action="store_true", help="evaluate the cloud teacher itself (sanity check)")
    s.add_argument("--limit", type=int, default=0)
    s.add_argument("--workers", type=int, default=1)
    s.add_argument("--out")
    s.set_defaults(fn=cmd_eval)

    s = sub.add_parser("score-file", help="score a distil predictions file (teacher or SLM) with our offline metrics")
    s.add_argument("predictions")
    s.add_argument("--name", required=True)
    s.add_argument("--model")
    s.add_argument("--heldout", default="data/distil-upload/heldout.jsonl")
    s.add_argument("--out")
    s.set_defaults(fn=cmd_score_file)

    s = sub.add_parser("compare", help="side-by-side metrics table for eval runs")
    s.add_argument("runs", nargs="+")
    s.set_defaults(fn=cmd_compare)

    s = sub.add_parser("days", help="list recent project-days found locally")
    s.add_argument("--last", type=int, default=20)
    s.set_defaults(fn=cmd_days)

    s = sub.add_parser("review", help="review one project-day with the LOCAL model (fully offline)")
    s.add_argument("--project")
    s.add_argument("--day", help="YYYY-MM-DD (default: latest)")
    s.add_argument("--model")
    s.add_argument("--base-url")
    s.add_argument("--show-packet", action="store_true")
    s.add_argument("--all", action="store_true", help="review every project-day found")
    s.add_argument("--last", type=int, default=0, help="review the N most recent project-days")
    s.add_argument("--json", action="store_true")
    s.add_argument("--no-save", action="store_true", help="do not append to data/reviews.jsonl")
    s.set_defaults(fn=cmd_review)

    s = sub.add_parser("today", help="print today's stored review(s) as JSON (no model call)")
    s.add_argument("--project", help="one project (falls back to its latest day)")
    s.set_defaults(fn=cmd_today)

    s = sub.add_parser("distil-metrics", help="save distil labs' own judge scores (base / fine-tuned / teacher) for the dashboard")
    s.add_argument("--slm", nargs="*", default=[])
    s.add_argument("--teacher", nargs="*", default=[])
    s.add_argument("--label", default="Qwen3.5-2B")
    s.add_argument("--test-set", default="v2 rubric, 56 held-out days")
    s.add_argument("--out", default="runs/distil.json")
    s.set_defaults(fn=cmd_distil_metrics)

    s = sub.add_parser("lock", help="2-step login for the dashboard (password + SMS code via Vonage Verify)")
    s.add_argument("action", choices=["setup", "on", "off", "status"])
    s.add_argument("--phone")
    s.set_defaults(fn=cmd_lock)

    s = sub.add_parser("model", help="show or switch the local reviewer: fine-tuned 2B (lite) or 4B (best)")
    s.add_argument("size", nargs="?", choices=["2b", "4b", "status"], default="status")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_model)

    s = sub.add_parser("speak", help="Gradium text-to-speech into a .wav (optional, online)")
    s.add_argument("text")
    s.add_argument("--out", required=True)
    s.set_defaults(fn=cmd_speak)

    s = sub.add_parser("ask", help="ask your history a question (ClickHouse + rule-based coach, offline)")
    s.add_argument("question")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_ask)

    s = sub.add_parser("digest", help="weekly digest: where you are lacking, where you improved, one goal (offline)")
    s.add_argument("--projects", help="comma separated (default: your chosen projects)")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_digest)

    s = sub.add_parser("rules", help="suggest CLAUDE.md / AGENTS.md working agreements from your recurring mistakes")
    s.add_argument("--project")
    s.add_argument("--file", choices=["CLAUDE.md", "AGENTS.md"])
    s.add_argument("--apply", action="store_true", help="write them into a marked block in the project's file")
    s.add_argument("--only", type=int, nargs="*", default=[], help="indexes of the suggestions to write (default: all)")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_rules)

    s = sub.add_parser("sql", help="read-only ClickHouse SQL (chDB) over your review history, e.g. "
                                   "\"SELECT project, avg(day_score) FROM reviews GROUP BY project\"")
    s.add_argument("query")
    s.set_defaults(fn=cmd_sql)

    s = sub.add_parser("mcp", help="run Hindsight as an MCP server (stdio) for your coding agent")
    s.set_defaults(fn=cmd_mcp)

    s = sub.add_parser("serve", help="local dashboard: scores, trends, quotes, base-vs-tuned eval (offline)")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--no-sql-model", action="store_true", help="do not start the 0.8B SQL model for Ask (saves ~1 GB)")
    s.set_defaults(fn=cmd_serve)

    args = p.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
