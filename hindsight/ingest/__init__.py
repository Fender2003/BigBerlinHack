"""Load local Claude Code and Codex sessions and group them into (project, day) units."""
from __future__ import annotations

import os
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Dict, Iterable, List, Optional, Tuple
from zoneinfo import ZoneInfo

from ..models import Chat
from . import claude_code, codex


def local_tz():
    return ZoneInfo(os.environ.get("HINDSIGHT_TIMEZONE", "Europe/Berlin"))


@dataclass
class Day:
    project: str
    day: date
    chats: List[Chat] = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"{self.project}@{self.day.isoformat()}"


def load_chats(providers: Iterable[str] = ("claude", "codex")) -> List[Chat]:
    chats: List[Chat] = []
    if "claude" in providers:
        chats.extend(claude_code.discover())
    if "codex" in providers:
        chats.extend(codex.discover())
    return chats


def group_days(chats: Iterable[Chat], tz=None) -> List[Day]:
    """Split every chat by the local day of each prompt, then group chats per (project, day)."""
    tz = tz or local_tz()
    buckets: Dict[Tuple[str, date], Dict[str, Chat]] = defaultdict(dict)
    for chat in chats:
        for turn in chat.turns:
            ts = turn.ts or datetime.now(timezone.utc)
            day = ts.astimezone(tz).date()
            part = buckets[(chat.project, day)].setdefault(
                chat.session_id, Chat(chat.session_id, chat.provider, chat.cwd))
            part.turns.append(turn)
    days = [Day(project, day, list(parts.values())) for (project, day), parts in buckets.items()]
    return sorted(days, key=lambda d: (d.day, d.project))


def find_day(days: List[Day], project: Optional[str], day: Optional[date]) -> Optional[Day]:
    matches = [d for d in days if (project is None or d.project == project) and (day is None or d.day == day)]
    return matches[-1] if matches else None
