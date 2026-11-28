"""hindsight CLI.

Data + training:   packets, synth, label, export, job-description
Evaluation:        eval, compare
Offline use:       days, review
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from . import dataset, evaluate, llm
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
    rows = dataset.synthesize(llm.teacher(), a.n, seed=a.seed, workers=a.workers)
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
    Path(a.out).write_text(json.dumps(dataset.job_description(), indent=2) + "\n")
    print(f"wrote {a.out}")


def cmd_eval(a):
    rows = dataset.read_jsonl(Path(a.heldout))
    if a.limit:
        rows = rows[: a.limit]
    client = llm.teacher() if a.teacher else llm.local(a.model, a.base_url)
    preds = evaluate.run(client, rows, workers=a.workers)
    result = evaluate.metrics(rows, preds)
    out = Path(a.out or f"runs/{a.name}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"name": a.name, "model": client.model, "metrics": result, "predictions": preds}, indent=1))
    print(json.dumps(result, indent=2))
    print(f"saved -> {out}")


def cmd_compare(a):
    results = {}
    for path in a.runs:
        data = json.loads(Path(path).read_text())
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


def cmd_review(a):
    days = group_days(load_chats())
    day = find_day(days, a.project, date.fromisoformat(a.day) if a.day else None)
    if day is None:
        sys.exit("no matching project-day; see `hindsight days`")
    packet = build(day)
    if a.show_packet:
        print(packet.text)
    reply = llm.local(a.model, a.base_url).judge(packet.text)
    data = extract_json(reply.content)
    errors = schema_errors(data)
    checked = verify(data, packet.text, packet.allowed)
    print(render(checked["judgment"], packet.key))
    print(f"\n({reply.seconds:.1f}s on {reply.model}; contract: {checked['stats']}"
          + (f"; schema issues: {errors}" if errors else "") + ")")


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
    s.set_defaults(fn=cmd_review)

    args = p.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
