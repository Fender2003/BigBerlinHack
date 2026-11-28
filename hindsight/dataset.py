"""Training/eval data: local packets, synthetic packets, teacher labels, and distil labs export."""
from __future__ import annotations

import json
import random
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .llm import ChatClient
from .schema import DIMENSIONS, SYSTEM_PROMPT, extract_json, schema_errors, verify

SCORE_ONLY_RE = re.compile(r"^SCORE ONLY:\s*(.*)$", re.M)


def allowed_from_text(packet_text: str) -> List[str]:
    m = SCORE_ONLY_RE.search(packet_text)
    if not m:
        return []
    return [d.strip() for d in m.group(1).split(",") if d.strip() in DIMENSIONS]


def write_jsonl(path: Path, rows: Iterable[Dict[str, Any]]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with open(path, "w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            n += 1
    return n


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
    return [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]


# ---------------------------------------------------------------- synthetic packets (no private data involved)

PROJECTS = [
    ("payments-api", "Python FastAPI + Postgres"), ("checkout-web", "TypeScript Next.js"), ("infra-tools", "Go CLI"),
    ("ml-pipeline", "Python PyTorch + Airflow"), ("mobile-notes", "Swift iOS"), ("crm-backend", "Java Spring Boot"),
    ("chat-widget", "React + Vite"), ("data-sync", "Rust tokio service"), ("auth-service", "Node.js Express + Redis"),
    ("analytics-dashboard", "Vue 3 + D3"), ("inventory", "Django + Celery"), ("game-server", "C# .NET"),
    ("docs-site", "Astro + MDX"), ("etl-jobs", "Python pandas + dbt"), ("vscode-extension", "TypeScript VS Code API"),
    ("billing-worker", "Elixir Phoenix"), ("search-indexer", "Python + Elasticsearch"), ("iot-gateway", "C++ embedded"),
]
LEVELS = ["strong", "average", "weak", "absent"]
STORIES = [
    "implements a new feature end to end", "chases a production bug", "refactors a messy module",
    "adds auth / permissions to an endpoint", "writes a data migration", "integrates a third-party API with keys",
    "speeds up a slow query", "sets up CI and tests", "prototypes quickly under time pressure",
    "fixes flaky tests", "upgrades a dependency with breaking changes", "builds a UI form with validation",
    "plans a feature in plan mode, then implements it in small steps", "test-drives a bug fix",
    "lets the agent build a whole feature in one go", "has a subagent review a risky change before merging",
]
# Claude Code / engineering habits to show (or violate) in a synthetic day, so every finding kind appears in training.
HABITS = [
    "uses plan mode (TOOLS: ExitPlanMode) before letting the agent edit", "asks the agent to ask clarifying questions first",
    "writes the failing test before the fix", "tells the agent which command proves the work is done, and it runs it",
    "has a fresh subagent review the diff (TOOLS: Agent: review ...)", "updates CLAUDE.md with a project convention",
    "attaches a screenshot of the broken UI", "corrects the agent and explains why",
    "repeats the same failed prompt word for word", "accepts a 300+ line change with a bare 'ok'",
    "lets one turn rewrite 500+ lines", "pastes an API key into the prompt", "runs git push --force",
]

SYNTH_INSTRUCTIONS = """You generate realistic EVIDENCE PACKETS that summarise one day of a developer working with AI coding
agents (Claude Code or Codex). Output ONLY the packet text, no commentary, no code fences. Follow this exact layout:

SCORE ONLY: <comma separated subset of prompt_craft, design, debugging, verification, security that the day gives material for>

PROJECT: <name> | DAY: <YYYY-MM-DD> | chats: <n> | turns: <n> | lines changed: <n> | test runs: <n> | failed commands: <n>

FINDINGS (measured, already final):
- [+] <dimension>: <measured fact> (chat A T<turn>)
- [-] <dimension>: <measured fact> (chat B T<turn>)
(or "- none")

WORK:
Chat A (<claude|codex>, <n> turns):
  [A0] DEV: "<the developer's prompt, written as real developers type: typos, terse or detailed>"
    EDITS: <file> +<added>/-<removed>, <file> +<added>/-<removed>
    TOOLS: <optional: agent tools used this turn, e.g. ExitPlanMode, Agent: review the diff, Skill: deploy, Claude_Browser tool>
    RAN: <command> -> ok
    RAN: <command> -> FAILED | <short error tail>
    (+<n> other commands)
    AGENT: "<the agent's final reply for that turn, 1-3 sentences>"
  (+<n> smaller turns omitted)

ADDED CODE (excerpts):
--- <file>
  <a few added code lines>

Measured findings must be consistent with the WORK lines (e.g. a failing test run appears as RAN ... -> FAILED).
A DEV line may end with " [+N image(s)]" when screenshots were attached.
Findings use only these kinds: vague follow-up prompt, detailed prompt with constraints or acceptance criteria,
shared concrete error output with the agent, asked for a plan/trade-offs/structure, pasted a secret into the prompt
(shown as [SECRET]), risky command run, test run passed/failed, N lines changed and no test run recorded,
last test run of the day failed, three vague 'fix it' prompts in a row, used plan mode before letting the agent edit,
had the agent ask clarifying questions before building, one turn changed N lines (hard to review),
updated the agent's project memory / instructions (CLAUDE.md, AGENTS.md, commands), attached N screenshot(s)/image(s)
as context, corrected the agent and explained why, repeated the same prompt instead of adding information,
gave the agent a check to run and it ran commands, wrote/updated the test before the code (test-first),
asked for an independent review of the change, accepted a N-line change with a bare 'ok'.
Length: 1500-6000 characters. Use 1-3 chats and 3-12 shown turns."""


def synth_brief(rng: random.Random) -> str:
    project, stack = rng.choice(PROJECTS)
    levels = {d: rng.choice(LEVELS) for d in DIMENSIONS}
    levels["prompt_craft"] = rng.choice(LEVELS[:3])
    day = f"2026-{rng.randint(1, 11):02d}-{rng.randint(1, 28):02d}"
    agent = rng.choice(["claude", "codex", "claude and codex"])
    habits = "; ".join(rng.sample(HABITS, rng.randint(1, 3)))
    traits = "; ".join(f"{d}: {lvl}" + (" (not exercised today: leave it out of SCORE ONLY)" if lvl == "absent" else "")
                       for d, lvl in levels.items())
    return (f"Project {project} ({stack}), day {day}, agent(s): {agent}. Story: the developer {rng.choice(STORIES)}.\n"
            f"Developer quality today per dimension -> {traits}.\n"
            f"Habits to show today (keep FINDINGS consistent with them): {habits}.\n"
            "Show the quality through concrete behaviour (prompts, what they ran, what they accepted), never by stating it.")


def synthesize(client: ChatClient, n: int, seed: int = 7, workers: int = 4) -> List[Dict[str, Any]]:
    rng = random.Random(seed)  # nosec B311 - reproducible data sampling, not security
    briefs = [synth_brief(rng) for _ in range(n)]

    def one(i_brief):
        i, brief = i_brief
        try:
            reply = client.complete([{"role": "system", "content": SYNTH_INSTRUCTIONS}, {"role": "user", "content": brief}])
        except Exception as exc:  # noqa: BLE001 - keep going on single failures
            print(f"  synth {i}: {exc}")
            return None
        text = reply.content.strip().strip("`").strip()
        if not text.startswith("SCORE ONLY:") or "WORK:" not in text:
            print(f"  synth {i}: malformed packet, skipped")
            return None
        return {"key": f"synthetic-{seed}-{i}", "source": "synthetic", "packet": text[:9000],
                "allowed": allowed_from_text(text), "brief": brief}

    with ThreadPoolExecutor(workers) as pool:
        rows = list(pool.map(one, enumerate(briefs)))
    return [r for r in rows if r]


# ---------------------------------------------------------------- teacher labels

def label(client: ChatClient, rows: List[Dict[str, Any]], workers: int = 4) -> List[Dict[str, Any]]:
    def one(row):
        try:
            reply = client.judge(row["packet"])
            data = extract_json(reply.content)
        except Exception as exc:  # noqa: BLE001
            print(f"  label {row['key']}: {exc}")
            return None
        errors = schema_errors(data)
        if errors:
            print(f"  label {row['key']}: schema errors {errors[:3]}")
            return None
        allowed = row.get("allowed") or allowed_from_text(row["packet"])
        checked = verify(data, row["packet"], allowed)
        return {**row, "allowed": allowed, "label": checked["judgment"], "label_stats": checked["stats"],
                "teacher": reply.model}

    with ThreadPoolExecutor(workers) as pool:
        out = list(pool.map(one, rows))
    return [r for r in out if r]


# ---------------------------------------------------------------- distil labs export

def to_example(row: Dict[str, Any]) -> Dict[str, Any]:
    answer = json.dumps(row["label"], ensure_ascii=False, separators=(",", ":"))
    return {"messages": [{"role": "user", "content": row["packet"]}, {"role": "assistant", "content": answer}]}


def split(rows: List[Dict[str, Any]], test_frac: float, seed: int = 13) -> tuple[list, list]:
    """Stratified by source so the held-out set covers real and synthetic days alike."""
    rng = random.Random(seed)  # nosec B311 - reproducible train/test split, not security
    train, test = [], []
    for source in sorted({r.get("source", "local") for r in rows}):
        group = [r for r in rows if r.get("source", "local") == source]
        rng.shuffle(group)
        k = round(len(group) * test_frac)
        test.extend(group[:k])
        train.extend(group[k:])
    return train, test


def export_distil(rows: List[Dict[str, Any]], out_dir: Path, test_frac: float = 0.35,
                  config_dir: Optional[Path] = None) -> Dict[str, int]:
    train, test = split(rows, test_frac)
    out_dir.mkdir(parents=True, exist_ok=True)
    n_train = write_jsonl(out_dir / "train.jsonl", (to_example(r) for r in train))
    n_test = write_jsonl(out_dir / "test.jsonl", (to_example(r) for r in test))
    # Keep the raw held-out rows (packet, allowed, gold label) for our own offline eval harness.
    write_jsonl(out_dir / "heldout.jsonl", test)
    if config_dir:
        for name in ("config.yaml", "job_description.json"):
            src = config_dir / name
            if src.exists():
                (out_dir / name).write_text(src.read_text())
    return {"train": n_train, "test": n_test}


def job_description() -> Dict[str, str]:
    return {
        "task_description": SYSTEM_PROMPT,
        "llm_as_a_judge_instructions": (
            "Grade the answer against the input packet and the reference answer. Mark it good only if ALL hold: "
            "(1) it is a single valid JSON object with keys summary, dimensions (exactly prompt_craft, design, debugging, "
            "verification, security, each with score, reason, quote) and moments; "
            "(2) dimensions not listed in the packet's 'SCORE ONLY' line have score null; "
            "(3) every non-null score and every moment has a quote that appears verbatim in the input packet; "
            "(4) each score is within 1 point of the reference answer's score for that dimension, and a dimension the "
            "reference scored is not left null without reason; "
            "(5) the summary and reasons are concrete, short, and never contradict the FINDINGS section; "
            "(6) each reason starts with the name of the principle it judges (as listed in the task description)."),
        "synthetic_data_generation_instructions": (
            "Inputs are evidence packets summarising ONE developer-day with AI coding agents, in exactly the layout of "
            "the examples: 'SCORE ONLY:' line, 'PROJECT:' stats line, 'FINDINGS (measured, already final):' bullets, "
            "'WORK:' with chats, [A0]-style turns, DEV prompts, EDITS, optional TOOLS lines (plan mode, subagents, skills), "
            "RAN lines with -> ok / -> FAILED, AGENT replies, "
            "and optional 'ADDED CODE (excerpts):'. Vary languages, stacks, project types, number of chats and turns, "
            "developer skill per dimension (strong, average, weak) and which dimensions appear under SCORE ONLY. "
            "Include realistic messy prompts, blind 'fix it' loops, careful hypothesis-driven debugging, skipped tests, "
            "plan mode and clarifying questions before building, test-first work, giving the agent a check to run, "
            "independent review by a subagent, CLAUDE.md updates, huge single-turn edits accepted with a bare 'ok', "
            "pasted secrets shown as [SECRET], risky commands, and good planning. Keep FINDINGS consistent with WORK. "
            "Outputs must follow the task description exactly; every quote must be copied verbatim from the packet."),
    }
