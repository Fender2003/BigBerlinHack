from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Iterator, Optional

from .. import safe_io

REMINDER_RE = re.compile(r"<(system-reminder|local-command-stdout|command-name|command-message|command-args)>.*?</\1>", re.S)
EXIT_RE = re.compile(r"(?:exit(?:ed with)? code|Exit code)[:\s]+(-?\d+)", re.I)


def read_jsonl(path: Path) -> Iterator[dict]:
    """Agent session logs, read through safe_io (only ~/.claude/projects, ~/.codex/sessions or allowed dirs)."""
    for line in safe_io.iter_lines(path, suffixes={".jsonl"}):
        line = line.strip()
        if not line:
            continue
        try:
            yield json.loads(line)
        except json.JSONDecodeError:
            continue


def parse_ts(value: object) -> Optional[datetime]:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


HARNESS_PREFIXES = ("<task-notification>", "<bash-input>", "<bash-stdout>", "<bash-stderr>", "<local-command",
                    "<command-", "<side-sessions-event>", "<ci-monitor-event>", "<user-prompt-submit-hook>")


def clean_prompt(text: str) -> str:
    """Strip harness-injected blocks; return "" for messages the harness (not the developer) wrote."""
    text = REMINDER_RE.sub("", text).strip()
    return "" if text.startswith(HARNESS_PREFIXES) else text


def diff_counts(old: str, new: str) -> tuple[int, int, str]:
    """Approximate (added, removed, added_text) between two snippets by line multiset."""
    old_lines, new_lines = old.splitlines(), new.splitlines()
    remaining = list(old_lines)
    added = []
    for line in new_lines:
        if line in remaining:
            remaining.remove(line)
        else:
            added.append(line)
    return len(added), len(remaining), "\n".join(added)


def tail(text: str, limit: int = 300) -> str:
    text = text.strip()
    return text if len(text) <= limit else "..." + text[-limit:]
