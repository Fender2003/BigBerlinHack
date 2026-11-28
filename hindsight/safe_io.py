"""The one place Hindsight touches files: every path is resolved and checked before it is opened.

Paths must resolve (symlinks followed) inside an allowed root and have an expected file type. Allowed roots are
Hindsight's own folders (data/, runs/, distil/, logs/, the repo's .env), ~/.hindsight, the agents' own log folders
(read only), the system temp dir (tests), plus any folders listed in HINDSIGHT_ALLOWED_DIRS (os.pathsep separated).
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Iterable, Iterator, List

ROOT = Path(__file__).resolve().parent.parent
DATA_SUFFIXES = {".jsonl", ".json", ".md", ".yaml", ".yml"}
DOTFILES = {".env"}


class UnsafePath(ValueError):
    """A path outside Hindsight's folders or of an unexpected type."""


def _roots(read_only: bool) -> List[Path]:
    roots = [ROOT / "data", ROOT / "runs", ROOT / "distil", ROOT / "logs", ROOT / "hindsight" / "web",
             Path.home() / ".hindsight", Path(tempfile.gettempdir())]
    if read_only:  # the agents' own session logs are only ever read
        roots += [Path.home() / ".claude" / "projects", Path.home() / ".codex" / "sessions"]
    roots += [Path(p) for p in os.environ.get("HINDSIGHT_ALLOWED_DIRS", "").split(os.pathsep) if p]
    return [r.expanduser().resolve() for r in roots]


def check(path, *, write: bool = False, suffixes: Iterable[str] = DATA_SUFFIXES) -> Path:
    """Resolve `path` and verify it is an allowed Hindsight file. Returns the resolved Path or raises UnsafePath."""
    raw = Path(os.fspath(path)).expanduser()
    if "\x00" in str(raw):
        raise UnsafePath("NUL byte in path")
    resolved = raw.resolve()
    allowed_name = resolved.suffix in set(suffixes) or (resolved.name in DOTFILES and resolved.parent == ROOT)
    if not allowed_name:
        raise UnsafePath(f"unexpected file type: {resolved.name}")
    if resolved.name in DOTFILES and resolved.parent == ROOT:
        return resolved
    for base in _roots(read_only=not write):
        if resolved == base or base in resolved.parents:
            return resolved
    raise UnsafePath(f"{resolved} is outside Hindsight's folders (set HINDSIGHT_ALLOWED_DIRS to allow it)")


def read_text(path, **kw) -> str:
    return check(path, **kw).read_text(encoding="utf-8", errors="replace")


def iter_lines(path, **kw) -> Iterator[str]:
    with check(path, **kw).open(encoding="utf-8", errors="replace") as fh:
        yield from fh


def write_text(path, text: str, **kw) -> Path:
    p = check(path, write=True, **kw)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def append_line(path, line: str, **kw) -> Path:
    p = check(path, write=True, **kw)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fh:
        fh.write(line.rstrip("\n") + "\n")
    return p


def write_jsonl(path, rows: Iterable[dict]) -> int:
    p = check(path, write=True)
    p.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with p.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            n += 1
    return n


def read_jsonl(path) -> List[dict]:
    out = []
    for line in iter_lines(path):
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out
