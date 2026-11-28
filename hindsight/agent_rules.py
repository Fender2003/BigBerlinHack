"""Close the loop: turn your recurring mistakes into working agreements for the agent (CLAUDE.md / AGENTS.md).

Offline and rule-based: recurring rule findings over your recent days -> concrete instructions the agent reads at the
start of every session. Written only on explicit request, into a marked block that is replaced on the next update and
never touches the rest of the file.
"""
from __future__ import annotations

import os
import re
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional

from .models import TEST_RE

START = "<!-- hindsight:rules:start -->"
END = "<!-- hindsight:rules:end -->"
FILES = ("CLAUDE.md", "AGENTS.md")
RECENT_DAYS = 30

# (finding pattern, minimum days seen, principle, rule text). {test} is the project's own test command.
RULES = [
    (r"no test run recorded|last test run of the day failed|test run failed", 2, "Give the agent a check to run",
     "Before saying a task is done, run {test} and show me the result. Never finish with failing tests."),
    (r"one turn changed", 2, "Small changes",
     "Keep changes small: propose a short plan first, then change one or two files per step and stop for my review."),
    (r"accepted a .*bare|never opened", 1, "Own the output",
     "After every change, list the files you changed with a one-line summary each, so I can review them."),
    (r"pasted a secret", 1, "No secrets",
     "Never ask me to paste API keys, tokens or passwords into the chat. Read them from environment variables (.env) and refer to them by name."),
    (r"risky command", 1, "Safe commands",
     "Before running destructive commands (rm -rf, git push --force, git reset --hard, curl | sh, --no-verify), show the command and wait for my OK."),
    (r"vague follow-up|fix it' prompts|repeated the same prompt", 2, "Evidence first",
     "If my request is vague (for example \"fix it\"), ask me for the exact error output and the expected behaviour before changing code."),
    (r"editor showed \d+ error", 2, "Finish green",
     "Before finishing, check the build or type checker and fix any errors you introduced."),
]
RUNNER_RE = re.compile(r"^(\S*/)?(python3?|uv|npm|pnpm|yarn|bun|npx|pytest|go|cargo|make|mvn|gradle|dotnet|swift|rspec|tox|nox|"
                       r"vitest|jest|mocha|ctest|phpunit)\b")
TEST_CMD_RE = re.compile(r"test run (?:passed|failed): (.+?)\s*(?:\(chat|$)")


def _recent(reviews: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    days = sorted({r["day"] for r in reviews})[-RECENT_DAYS:]
    return [r for r in reviews if r["day"] in days]


def _test_segment(cmd: str) -> Optional[str]:
    """'cd app && .venv/bin/python -m pytest -q tests | tail' -> '.venv/bin/python -m pytest -q tests'."""
    if "<<" in cmd or "..." in cmd:
        return None
    segs = re.split(r"&&|\|\||;|\|", cmd)
    for i, seg in enumerate(segs):
        seg = " ".join(seg.strip().strip("()").split())
        if not (TEST_RE.search(seg) and RUNNER_RE.match(seg) and len(seg) <= 60 and not re.search(r"[<>$`*]", seg)):
            continue
        if i == len(segs) - 1 and len(cmd) >= 45:  # findings keep only 60 chars: drop args that may be cut off
            words = seg.split()
            k = next(j for j, w in enumerate(words) if TEST_RE.search(" ".join(words[: j + 1])))
            keep = words[: k + 1]
            for w in words[k + 1:]:
                if not re.fullmatch(r"-[qvxs]+|--[a-zA-Z][\w-]*|--", w):
                    break
                keep.append(w)
            seg = " ".join(keep)
        return seg
    return None


def test_command(reviews: List[Dict[str, Any]]) -> Optional[str]:
    """The project's most used test command, from rule findings like 'test run passed: pytest -q'."""
    c: Counter = Counter()
    for r in reviews:
        for f in r.get("findings") or []:
            m = TEST_CMD_RE.search(f)
            seg = _test_segment(m.group(1)) if m else None
            if seg:
                c[seg] += 1
    return c.most_common(1)[0][0] if c else None


def suggest(reviews: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Suggested rules for ONE project's reviews, most frequent problem first."""
    recent = _recent(reviews)
    test = test_command(reviews)
    out = []
    for pattern, min_days, principle, text in RULES:
        days = sorted({r["day"] for r in recent for f in r.get("findings") or [] if f.startswith("[-]") and re.search(pattern, f)})
        times = sum(1 for r in recent for f in r.get("findings") or [] if f.startswith("[-]") and re.search(pattern, f))
        if len(days) >= min_days:
            rule = text.format(test=f"`{test}`" if test else "the project's tests (add a minimal test if there are none)")
            out.append({"principle": principle, "rule": rule, "times": times, "days": len(days), "last_seen": days[-1]})
    return sorted(out, key=lambda x: (-x["days"], -x["times"]))


def block(rules: List[Dict[str, Any]]) -> str:
    lines = [START, "## Working agreements (suggested by Hindsight from my recent sessions)", ""]
    lines += [f"- {r['rule']}" for r in rules]
    return "\n".join(lines + ["", END])


def preview(root: Path, filename: str, rules: List[Dict[str, Any]]) -> str:
    """The file content after applying the rules (existing text kept; our block replaced or appended)."""
    path = root / filename
    current = path.read_text(encoding="utf-8") if path.exists() else ""
    new_block = block(rules)
    if START in current and END in current:
        before, rest = current.split(START, 1)
        after = rest.split(END, 1)[1]
        return before + new_block + after
    sep = "" if not current else ("\n" if current.endswith("\n") else "\n\n")
    return current + sep + new_block + "\n"


def apply(root: str, filename: str, rules: List[Dict[str, Any]]) -> Path:
    """Write the rules block into <root>/<filename>. Only CLAUDE.md / AGENTS.md in an existing directory."""
    if filename not in FILES:
        raise ValueError("filename must be CLAUDE.md or AGENTS.md")
    base = Path(os.path.realpath(root))
    if not base.is_dir():
        raise ValueError("project folder not found")
    target = base / filename
    if target.is_symlink():
        raise ValueError("refusing to write through a symlink")
    text = preview(base, filename, rules)
    tmp = target.with_suffix(".md.hindsight-tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, target)
    return target


_ROOTS: Dict[str, Dict[str, Any]] = {}


def project_roots(refresh: bool = False) -> Dict[str, Dict[str, Any]]:
    """project name -> {"root": folder, "providers": [...]}, from the agents' own logs (cached)."""
    global _ROOTS
    if _ROOTS and not refresh:
        return _ROOTS
    from .ingest import load_chats
    roots: Dict[str, Dict[str, Any]] = {}
    for chat in load_chats():
        if not chat.cwd or not os.path.isdir(chat.cwd):
            continue
        r = roots.setdefault(chat.project, {"root": chat.cwd, "providers": set(), "turns": 0})
        r["providers"].add(chat.provider)
        if len(chat.turns) > r["turns"]:
            r["root"], r["turns"] = chat.cwd, len(chat.turns)
    _ROOTS = {k: {"root": v["root"], "providers": sorted(v["providers"])} for k, v in roots.items()}
    return _ROOTS


def for_project(project: str, reviews: List[Dict[str, Any]]) -> Dict[str, Any]:
    rs = [r for r in reviews if r["project"] == project]
    info = project_roots().get(project, {})
    files = [f for f, p in (("CLAUDE.md", "claude"), ("AGENTS.md", "codex")) if p in info.get("providers", [])] or ["CLAUDE.md"]
    root = info.get("root")
    existing = {f: (Path(root, f).exists() and START in Path(root, f).read_text(encoding="utf-8", errors="replace"))
                for f in FILES} if root else {}
    return {"project": project, "root": root, "files": files, "test_command": test_command(rs),
            "rules": suggest(rs), "has_block": existing}


def apply_for_project(project: str, filename: str, rules: List[str], reviews: List[Dict[str, Any]]) -> Path:
    """Write the chosen suggested rules (exact texts from suggest()) into the project's CLAUDE.md / AGENTS.md."""
    info = for_project(project, reviews)
    if not info["root"]:
        raise ValueError("project folder not found in the agent logs")
    allowed = {r["rule"]: r for r in info["rules"]}
    chosen = [allowed[t] for t in rules if t in allowed]  # only rules we suggested: no free text reaches the file
    if not chosen:
        raise ValueError("no suggested rules selected")
    return apply(info["root"], filename, chosen)
