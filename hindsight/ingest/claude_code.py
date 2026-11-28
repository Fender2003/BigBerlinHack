"""Parse Claude Code transcripts (~/.claude/projects/<project>/<session>.jsonl)."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

from ..models import Chat, Command, Edit, Turn
from .common import EXIT_RE, clean_prompt, diff_counts, parse_ts, read_jsonl, tail

EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
SHELL_TOOLS = {"Bash"}
# Read-only/bookkeeping tools are not interesting evidence of how the developer steered the agent.
READ_TOOLS = {"Read", "Glob", "Grep", "LS", "WebFetch", "WebSearch", "BashOutput", "KillShell", "ToolSearch"}


def _image_count(content: object) -> int:
    return sum(1 for c in content if isinstance(c, dict) and c.get("type") == "image") if isinstance(content, list) else 0


def _user_text(content: object) -> Optional[str]:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        if any(isinstance(c, dict) and c.get("type") == "tool_result" for c in content):
            return None
        parts = [c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text"]
        return "\n".join(parts) if parts else None
    return None


def _result_text(block: dict) -> str:
    content = block.get("content")
    if isinstance(content, list):
        return "\n".join(c.get("text", "") for c in content if isinstance(c, dict))
    return str(content or "")


def _edit_from_input(name: str, data: dict) -> Optional[Edit]:
    path = data.get("file_path") or data.get("notebook_path") or ""
    if not path:
        return None
    if name == "Write":
        text = data.get("content") or ""
        return Edit(path, added=len(text.splitlines()), added_text=text, created=True)
    if name == "MultiEdit":
        a = r = 0
        texts = []
        for e in data.get("edits") or []:
            da, dr, t = diff_counts(e.get("old_string", ""), e.get("new_string", ""))
            a, r = a + da, r + dr
            texts.append(t)
        return Edit(path, a, r, "\n".join(texts))
    if name == "NotebookEdit":
        text = data.get("new_source") or ""
        return Edit(path, added=len(text.splitlines()), added_text=text)
    a, r, t = diff_counts(data.get("old_string", ""), data.get("new_string", ""))
    return Edit(path, a, r, t)


def parse_session(path: Path) -> Optional[Chat]:
    chat: Optional[Chat] = None
    turn: Optional[Turn] = None
    pending: Dict[str, Command] = {}
    for rec in read_jsonl(path):
        kind = rec.get("type")
        if kind not in ("user", "assistant") or rec.get("isSidechain") or rec.get("isMeta"):
            continue
        if chat is None:
            chat = Chat(session_id=rec.get("sessionId") or path.stem, provider="claude", cwd=rec.get("cwd") or "")
        msg = rec.get("message") or {}
        content = msg.get("content")
        if kind == "user":
            text = _user_text(content)
            if text is not None:
                prompt = clean_prompt(text)
                if prompt and not prompt.startswith(("Caveat:", "[Request interrupted")):
                    turn = Turn(index=len(chat.turns), prompt=prompt, ts=parse_ts(rec.get("timestamp")),
                                images=_image_count(content))
                    chat.turns.append(turn)
                continue
            for block in content if isinstance(content, list) else []:
                if not isinstance(block, dict) or block.get("type") != "tool_result":
                    continue
                cmd = pending.pop(block.get("tool_use_id", ""), None)
                if cmd is None:
                    continue
                out = _result_text(block)
                m = EXIT_RE.search(out)
                cmd.exit_code = int(m.group(1)) if m else (1 if block.get("is_error") else 0)
                cmd.failed = bool(block.get("is_error")) or (cmd.exit_code not in (0, None))
                cmd.output_tail = tail(out)
            continue
        if turn is None:
            continue
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text" and block.get("text"):
                turn.agent_text = block["text"]  # keep the latest reply: usually the wrap-up
            elif block.get("type") == "tool_use":
                name, data = block.get("name", ""), block.get("input") or {}
                if name in SHELL_TOOLS and data.get("command"):
                    cmd = Command(cmd=str(data["command"]))
                    turn.commands.append(cmd)
                    pending[block.get("id", "")] = cmd
                elif name in EDIT_TOOLS:
                    edit = _edit_from_input(name, data)
                    if edit:
                        turn.edits.append(edit)
                elif name and name not in READ_TOOLS:
                    desc = data.get("description") or data.get("subagent_type") or data.get("skill") or ""
                    turn.tools.append(f"{name}: {str(desc)[:80]}" if desc else name)
    if chat is None or not chat.turns:
        return None
    return chat


def discover(root: Optional[Path] = None):
    root = root or Path.home() / ".claude" / "projects"
    for path in sorted(root.glob("*/*.jsonl")):
        chat = parse_session(path)
        if chat:
            yield chat
