"""Deterministic findings: facts we can measure without a model (exit codes, test runs, risky commands, wording)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional

from .models import Chat
from .redact import has_secret

DESTRUCTIVE_RE = re.compile(
    r"(rm\s+-[a-z]*r[a-z]*f|git\s+push\s+(-f|--force)|git\s+reset\s+--hard|chmod\s+(-R\s+)?777|"
    r"curl[^|]*\|\s*(sudo\s+)?(ba|z)?sh|DROP\s+(TABLE|DATABASE)|--no-verify)", re.I)
VAGUE_RE = re.compile(r"^(fix( it| this)?|still (broken|not working|failing)|doesn'?t work|not working|try again|again|"
                      r"same error|it'?s broken|wrong)\b", re.I)
ERROR_EVIDENCE_RE = re.compile(r"(Traceback|Error:|Exception|FAILED|stack trace|\bat .+:\d+|exit code \d)", re.I)
CRITERIA_RE = re.compile(r"\b(should|must|acceptance|expected|so that|make sure|edge case|test(s)? (for|that))\b", re.I)
DESIGN_RE = re.compile(r"\b(plan|trade-?offs?|architecture|design|approach|alternatives?|scal(e|able|ability)|refactor)\b", re.I)
SECURITY_TOPIC_RE = re.compile(
    r"\b(auth\w*|token|password|secret|api[_ ]?key|csrf|xss|sql|inject\w*|permission|sanitiz\w*|validat\w*|"
    r"encrypt\w*|cors|session|cookie|oauth|jwt|subprocess|eval\(|exec\()", re.I)


@dataclass
class Finding:
    dimension: str
    polarity: int  # +1 strength, -1 risk
    message: str
    chat: Optional[str] = None  # chat letter
    turn: Optional[int] = None

    def line(self) -> str:
        where = f" (chat {self.chat} T{self.turn})" if self.chat is not None else ""
        return f"- [{'+' if self.polarity > 0 else '-'}] {self.dimension}: {self.message}{where}"


def letter(i: int) -> str:
    return chr(ord("A") + i) if i < 26 else f"Z{i}"


def find(chats: List[Chat]) -> List[Finding]:
    out: List[Finding] = []
    any_edits = any(t.edits for c in chats for t in c.turns)
    lines = sum(t.lines_changed for c in chats for t in c.turns)
    all_tests = [cmd for c in chats for t in c.turns for cmd in t.tests]
    for ci, chat in enumerate(chats):
        L = letter(ci)
        vague_run = 0
        for t in chat.turns:
            words = len(t.prompt.split())
            if VAGUE_RE.match(t.prompt.strip()) and words <= 8:
                vague_run += 1
                out.append(Finding("prompt_craft", -1, f"vague follow-up prompt ({words} words)", L, t.index))
                if vague_run == 3:
                    out.append(Finding("debugging", -1, "three vague 'fix it' prompts in a row (blind fix loop)", L, t.index))
            else:
                vague_run = 0
            if words >= 40 and CRITERIA_RE.search(t.prompt):
                out.append(Finding("prompt_craft", +1, "detailed prompt with constraints or acceptance criteria", L, t.index))
            if ERROR_EVIDENCE_RE.search(t.prompt) and words >= 10:
                out.append(Finding("debugging", +1, "shared concrete error output with the agent", L, t.index))
            if DESIGN_RE.search(t.prompt) and words >= 15:
                out.append(Finding("design", +1, "asked for a plan, trade-offs or structure", L, t.index))
            if has_secret(t.prompt):
                out.append(Finding("security", -1, "pasted a secret/credential into the prompt", L, t.index))
            for cmd in t.commands:
                if DESTRUCTIVE_RE.search(cmd.cmd):
                    out.append(Finding("security", -1, f"risky command run: {cmd.cmd[:60]}", L, t.index))
            for cmd in t.tests:
                status = "failed" if cmd.failed else "passed"
                out.append(Finding("verification", +1 if not cmd.failed else -1,
                                   f"test run {status}: {cmd.cmd[:60]}", L, t.index))
    if any_edits and not all_tests and lines >= 40:
        out.append(Finding("verification", -1, f"{lines} lines changed today and no test run recorded"))
    if all_tests and all_tests[-1].failed:
        out.append(Finding("verification", -1, "last test run of the day failed"))
    return out


def applicable_dimensions(chats: List[Chat], findings: List[Finding]) -> List[str]:
    """Dimensions the packet gives enough material to judge (the rest must stay null)."""
    turns = [t for c in chats for t in c.turns]
    text = " ".join(t.prompt for t in turns) + " " + " ".join(e.added_text[:2000] for t in turns for e in t.edits)
    lines = sum(t.lines_changed for t in turns)
    failed = any(cmd.failed for t in turns for cmd in t.commands)
    dims = ["prompt_craft"] if turns else []
    if lines >= 80 or any(f.dimension == "design" for f in findings) or sum(e.created for t in turns for e in t.edits) >= 2:
        dims.append("design")
    if failed or any(f.dimension == "debugging" for f in findings) or re.search(r"\b(bug|error|fail|broken|crash)", text, re.I):
        dims.append("debugging")
    if lines > 0:
        dims.append("verification")
    if any(f.dimension == "security" for f in findings) or SECURITY_TOPIC_RE.search(text):
        dims.append("security")
    return dims
