"""Mask secrets and personal paths before any text leaves the parser (packets, datasets, model input)."""
from __future__ import annotations

import re
from pathlib import Path

SECRET_PATTERNS = [
    re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"\bxox[abpr]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
]
ASSIGN_RE = re.compile(
    r"(?i)\b([A-Z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD|PASSWD)(?:_[A-Z0-9]+)?)\b(?<!_TOKENS)(\s*[=:]\s*)([\"']?)([^\s\"']{6,})\3")
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")


def has_secret(text: str) -> bool:
    return any(p.search(text) for p in SECRET_PATTERNS) or bool(ASSIGN_RE.search(text))


def redact(text: str) -> str:
    for pattern in SECRET_PATTERNS:
        text = pattern.sub("[SECRET]", text)
    text = ASSIGN_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}[SECRET]", text)
    text = EMAIL_RE.sub("[EMAIL]", text)
    home = str(Path.home())
    if home and home != "/":
        text = text.replace(home, "~")
    return text
