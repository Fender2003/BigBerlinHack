"""Provider-neutral records for an AI coding session."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional

TEST_RE = re.compile(
    r"\b(pytest|unittest|vitest|jest|mocha|go test|cargo test|npm (run )?test|pnpm (run )?test|yarn test|"
    r"bun test|mvn test|gradle test|rspec|phpunit|tox|nox|make test|ctest|swift test|dotnet test)\b"
)


@dataclass
class Command:
    cmd: str
    exit_code: Optional[int] = None
    failed: bool = False
    output_tail: str = ""

    @property
    def is_test(self) -> bool:
        return bool(TEST_RE.search(self.cmd))


@dataclass
class Edit:
    path: str
    added: int = 0
    removed: int = 0
    added_text: str = ""  # a sample of the added lines (for code excerpts)
    created: bool = False


@dataclass
class Turn:
    index: int
    prompt: str
    ts: Optional[datetime] = None
    agent_text: str = ""
    commands: List[Command] = field(default_factory=list)
    edits: List[Edit] = field(default_factory=list)
    # Agent tool calls other than shell/edit (e.g. ExitPlanMode, Task/Agent subagents, update_plan, mcp__*),
    # each as "name" or "name: short description".
    tools: List[str] = field(default_factory=list)
    images: int = 0  # screenshots/images attached to the prompt

    @property
    def lines_changed(self) -> int:
        return sum(e.added + e.removed for e in self.edits)

    @property
    def tests(self) -> List[Command]:
        return [c for c in self.commands if c.is_test]


@dataclass
class Chat:
    session_id: str
    provider: str  # "claude" | "codex"
    cwd: str
    turns: List[Turn] = field(default_factory=list)

    @property
    def project(self) -> str:
        return self.cwd.rstrip("/").split("/")[-1] or self.cwd
