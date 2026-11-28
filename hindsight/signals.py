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


TEST_FILE_RE = re.compile(r"(^|/)(tests?|__tests__|spec)/|(^|/)test_[^/]+$|_test\.[a-z]+$|\.(test|spec)\.[a-z]+$", re.I)
MEMORY_FILE_RE = re.compile(r"(^|/)(CLAUDE|AGENTS|GEMINI)\.md$|(^|/)\.cursorrules$|(^|/)\.claude/(commands|skills|agents)/", re.I)
INTERVIEW_RE = re.compile(r"\b(ask me (any |some )?(clarifying )?questions|interview me|before (you )?(start|build|writ|cod)\w*,? ask)", re.I)
CHECK_TO_RUN_RE = re.compile(r"\b(run (the )?(tests?|test suite|pytest|linter|lint|typecheck|build)|make sure (the )?(tests?|build|lint)\w* pass|"
                             r"until (the )?tests? pass|verify (it|this|that) (works|by)|tsc --noEmit|npm (run )?(test|lint|build))", re.I)
REVIEW_RE = re.compile(r"\b(review|audit|double[- ]check|second opinion|critique)\b", re.I)
STEER_RE = re.compile(r"^(no|nope|don'?t|stop|instead|that'?s (wrong|not)|not like that|revert|undo)\b", re.I)
REASON_RE = re.compile(r"\b(because|since|so that|otherwise|the reason)\b", re.I)
ACK_RE = re.compile(r"^(ok(ay)?|thanks?( you)?|great|nice|cool|perfect|looks good|lgtm|continue|go on|next|yes|yep|sure|done)[.! ]*$", re.I)
PLAN_TOOLS = {"ExitPlanMode", "EnterPlanMode"}
BIG_TURN_LINES = 400
BIG_ACCEPT_LINES = 200


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", text.lower()).split())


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


def command_part(cmd: str) -> str:
    """The shell command without heredoc bodies (`cat > f <<'EOF' ... EOF` writes text; its content is not executed)."""
    out, skip = [], None
    for line in cmd.splitlines():
        if skip is not None:
            if line.strip() == skip:
                skip = None
            continue
        out.append(line)
        m = re.search(r"<<-?\s*['\"]?(\w+)['\"]?", line)
        if m:
            skip = m.group(1)
    return "\n".join(out)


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
        prev = None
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
                if DESTRUCTIVE_RE.search(command_part(cmd.cmd)):
                    out.append(Finding("security", -1, f"risky command run: {cmd.cmd[:60]}", L, t.index))
            for cmd in t.tests:
                status = "failed" if cmd.failed else "passed"
                out.append(Finding("verification", +1 if not cmd.failed else -1,
                                   f"test run {status}: {cmd.cmd[:60]}", L, t.index))
            out.extend(_practice_findings(prev, t, L))
            prev = t
    if any_edits and not all_tests and lines >= 40:
        out.append(Finding("verification", -1, f"{lines} lines changed today and no test run recorded"))
    if all_tests and all_tests[-1].failed:
        out.append(Finding("verification", -1, "last test run of the day failed"))
    return out


def _practice_findings(prev, t, L: str) -> List[Finding]:
    """Engineering principles and Claude Code best practices visible in one turn (see PRINCIPLES in schema.py)."""
    out: List[Finding] = []
    tool_names = [x.split(":")[0] for x in t.tools]
    if any(n in PLAN_TOOLS for n in tool_names):
        out.append(Finding("design", +1, "used plan mode before letting the agent edit", L, t.index))
    if INTERVIEW_RE.search(t.prompt):
        out.append(Finding("design", +1, "had the agent ask clarifying questions before building", L, t.index))
    if t.lines_changed >= BIG_TURN_LINES:
        out.append(Finding("design", -1, f"one turn changed {t.lines_changed} lines (hard to review)", L, t.index))
    if any(MEMORY_FILE_RE.search(e.path) for e in t.edits):
        out.append(Finding("prompt_craft", +1, "updated the agent's project memory / instructions (CLAUDE.md, AGENTS.md, commands)", L, t.index))
    if t.images:
        out.append(Finding("prompt_craft", +1, f"attached {t.images} screenshot(s)/image(s) as context", L, t.index))
    if prev is not None and STEER_RE.match(t.prompt.strip()) and REASON_RE.search(t.prompt):
        out.append(Finding("prompt_craft", +1, "corrected the agent and explained why", L, t.index))
    if prev is not None and len(t.prompt) >= 20 and _norm(t.prompt) == _norm(prev.prompt):
        out.append(Finding("prompt_craft", -1, "repeated the same prompt instead of adding information", L, t.index))
    if CHECK_TO_RUN_RE.search(t.prompt) and t.commands:
        out.append(Finding("verification", +1, "gave the agent a check to run and it ran commands", L, t.index))
    code_edits = [i for i, e in enumerate(t.edits) if not TEST_FILE_RE.search(e.path)]
    test_edits = [i for i, e in enumerate(t.edits) if TEST_FILE_RE.search(e.path)]
    if test_edits and code_edits and test_edits[0] < code_edits[0]:
        out.append(Finding("verification", +1, "wrote/updated the test before the code (test-first)", L, t.index))
    if any(n in ("Agent", "Task") and REVIEW_RE.search(x) for n, x in zip(tool_names, t.tools)) or \
            (prev is not None and prev.lines_changed >= 40 and REVIEW_RE.search(t.prompt) and len(t.prompt.split()) >= 4):
        out.append(Finding("verification", +1, "asked for an independent review of the change", L, t.index))
    if prev is not None and prev.lines_changed >= BIG_ACCEPT_LINES and ACK_RE.match(t.prompt.strip()):
        out.append(Finding("verification", -1, f"accepted a {prev.lines_changed}-line change with a bare '{t.prompt.strip()[:12]}'", L, t.index))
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
