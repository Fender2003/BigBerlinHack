"""Parse Codex rollouts (~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl)."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, Optional

from ..models import Chat, Command, Edit, Turn
from .common import EXIT_RE, clean_prompt, parse_ts, read_jsonl, tail

SKIP_PREFIXES = ("<environment_context>", "<permissions", "<user_instructions>", "# AGENTS.md", "<turn_aborted>")
IDE_REQUEST_RE = re.compile(r"## My request for Codex:\s*(.*)", re.S)
PATCH_FILE_RE = re.compile(r"^\*\*\* (Add|Update|Delete) File: (.+)$")


def _user_prompt(payload: dict) -> Optional[str]:
    parts = [c.get("text", "") for c in payload.get("content") or [] if isinstance(c, dict)]
    text = "\n".join(p for p in parts if p).strip()
    if not text or text.startswith(SKIP_PREFIXES):
        return None
    if text.startswith("# Context from my IDE setup"):
        m = IDE_REQUEST_RE.search(text)
        if not m:
            return None
        text = m.group(1)
    return clean_prompt(text) or None


def parse_patch(patch: str) -> list[Edit]:
    edits: list[Edit] = []
    current: Optional[Edit] = None
    added: list[str] = []
    for line in patch.splitlines():
        m = PATCH_FILE_RE.match(line)
        if m:
            if current:
                current.added_text = "\n".join(added)
            current = Edit(path=m.group(2).strip(), created=m.group(1) == "Add")
            edits.append(current)
            added = []
        elif current and line.startswith("+") and not line.startswith("+++"):
            current.added += 1
            added.append(line[1:])
        elif current and line.startswith("-") and not line.startswith("---"):
            current.removed += 1
    if current:
        current.added_text = "\n".join(added)
    return edits


def _command_from_args(arguments: object) -> Optional[str]:
    try:
        data = json.loads(arguments) if isinstance(arguments, str) else (arguments or {})
    except json.JSONDecodeError:
        return None
    cmd = data.get("cmd") or data.get("command")
    if isinstance(cmd, list):
        cmd = " ".join(cmd[2:] if cmd[:2] in (["bash", "-lc"], ["zsh", "-lc"], ["sh", "-c"]) else cmd)
    return str(cmd) if cmd else None


def parse_session(path: Path) -> Optional[Chat]:
    chat: Optional[Chat] = None
    turn: Optional[Turn] = None
    pending: Dict[str, Command] = {}
    for rec in read_jsonl(path):
        payload = rec.get("payload") or {}
        if rec.get("type") == "session_meta":
            chat = Chat(session_id=payload.get("id") or path.stem, provider="codex", cwd=payload.get("cwd") or "")
            continue
        if chat is None or rec.get("type") != "response_item":
            continue
        ptype = payload.get("type")
        if ptype == "message" and payload.get("role") == "user":
            prompt = _user_prompt(payload)
            if prompt:
                images = sum(1 for c in payload.get("content") or [] if isinstance(c, dict) and c.get("type") == "input_image")
                turn = Turn(index=len(chat.turns), prompt=prompt, ts=parse_ts(rec.get("timestamp")), images=images)
                chat.turns.append(turn)
        elif turn is None:
            continue
        elif ptype == "message" and payload.get("role") == "assistant":
            text = "\n".join(c.get("text", "") for c in payload.get("content") or [] if isinstance(c, dict)).strip()
            if text:
                turn.agent_text = text
        elif ptype in ("function_call", "custom_tool_call"):
            name = payload.get("name", "")
            raw = payload.get("input") if ptype == "custom_tool_call" else payload.get("arguments")
            if name == "apply_patch" or (isinstance(raw, str) and raw.lstrip().startswith("*** Begin Patch")):
                turn.edits.extend(parse_patch(raw if isinstance(raw, str) else ""))
                continue
            if name in ("update_plan", "view_image") or name.startswith("mcp__"):
                turn.tools.append(name)
                continue
            cmd_text = _command_from_args(raw)
            if cmd_text and "apply_patch" in cmd_text and "*** Begin Patch" in cmd_text:
                turn.edits.extend(parse_patch(cmd_text))
            elif cmd_text:
                cmd = Command(cmd=cmd_text)
                turn.commands.append(cmd)
                pending[payload.get("call_id", "")] = cmd
        elif ptype in ("function_call_output", "custom_tool_call_output"):
            cmd = pending.pop(payload.get("call_id", ""), None)
            if cmd is None:
                continue
            out = payload.get("output")
            if isinstance(out, dict):
                code = (out.get("metadata") or {}).get("exit_code")
                out = out.get("output") or ""
            else:
                out = str(out or "")
                m = EXIT_RE.search(out)
                code = int(m.group(1)) if m else None
            cmd.exit_code = code
            cmd.failed = code not in (0, None)
            cmd.output_tail = tail(out.split("Output:", 1)[-1])
    if chat is None or not chat.turns:
        return None
    return chat


def discover(root: Optional[Path] = None):
    root = root or Path.home() / ".codex" / "sessions"
    for path in sorted(root.rglob("rollout-*.jsonl")):
        chat = parse_session(path)
        if chat:
            yield chat
