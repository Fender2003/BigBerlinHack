"""Minimal OpenAI-compatible chat client: the cloud teacher (labeling) and the local model (offline use)."""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import httpx

from .schema import RESPONSE_SCHEMA, SYSTEM_PROMPT


@dataclass
class Reply:
    content: str
    model: str
    tokens_in: int
    tokens_out: int
    seconds: float


class ChatClient:
    def __init__(self, base_url: str, model: str, api_key: str = "EMPTY", timeout: float = 180.0,
                 max_tokens: int = 1500, json_schema: bool = True, temperature: float = 0.0, retries: int = 0):
        self.base_url = base_url.rstrip("/")
        self.model, self.api_key, self.timeout = model, api_key, timeout
        self.max_tokens, self.json_schema, self.temperature = max_tokens, json_schema, temperature
        self.retries = retries

    def complete(self, messages: List[Dict[str, str]], response_format: Optional[Dict[str, Any]] = None) -> Reply:
        body: Dict[str, Any] = {"model": self.model, "messages": messages, "temperature": self.temperature,
                                "max_tokens": self.max_tokens}
        if response_format:
            body["response_format"] = response_format
        start = time.time()
        headers = {"Authorization": f"Bearer {self.api_key}"}
        with httpx.Client(timeout=self.timeout) as client:
            for attempt in range(self.retries + 1):
                try:
                    resp = client.post(f"{self.base_url}/chat/completions", json=body, headers=headers)
                except httpx.TransportError:
                    if attempt == self.retries:
                        raise
                    time.sleep(2 * 2 ** attempt)
                    continue
                if resp.status_code == 400 and response_format and response_format.get("type") == "json_schema" \
                        and body.get("response_format", {}).get("type") == "json_schema":
                    body["response_format"] = {"type": "json_object"}
                    continue
                if resp.status_code in (429, 500, 502, 503, 504, 529) and attempt < self.retries:
                    time.sleep(2 * 2 ** attempt)
                    continue
                break
            resp.raise_for_status()
            data = resp.json()
        usage = data.get("usage") or {}
        return Reply(content=data["choices"][0]["message"].get("content") or "", model=data.get("model", self.model),
                     tokens_in=usage.get("prompt_tokens", 0), tokens_out=usage.get("completion_tokens", 0),
                     seconds=time.time() - start)

    def judge(self, packet_text: str) -> Reply:
        fmt = ({"type": "json_schema", "json_schema": {"name": "hindsight_day", "strict": True, "schema": RESPONSE_SCHEMA}}
               if self.json_schema else None)
        return self.complete([{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": packet_text}], fmt)


def teacher(model: Optional[str] = None) -> ChatClient:
    key = os.environ.get("NEBIUS_API_KEY") or os.environ.get("HINDSIGHT_TEACHER_API_KEY")
    if not key:
        raise SystemExit("Set NEBIUS_API_KEY (or HINDSIGHT_TEACHER_API_KEY) in .env to label with the teacher model.")
    return ChatClient(os.environ.get("HINDSIGHT_TEACHER_BASE_URL", "https://api.tokenfactory.nebius.com/v1"),
                      model or os.environ.get("HINDSIGHT_TEACHER_MODEL", "deepseek-ai/DeepSeek-V4-Pro-0813"), key,
                      max_tokens=8000, retries=4, timeout=300.0)  # reasoning teachers spend ~1-3k tokens thinking before the JSON


def synth_teacher() -> ChatClient:
    """Cheaper/faster model for writing fictional packets (quality matters less than for labels)."""
    return teacher(os.environ.get("HINDSIGHT_SYNTH_MODEL", "deepseek-ai/DeepSeek-V4.1-Flash-1017-fast"))


def local(model: Optional[str] = None, base_url: Optional[str] = None) -> ChatClient:
    return ChatClient(base_url or os.environ.get("HINDSIGHT_LOCAL_BASE_URL", "http://127.0.0.1:8080/v1"),
                      model or os.environ.get("HINDSIGHT_LOCAL_MODEL", "default_model"),
                      os.environ.get("HINDSIGHT_LOCAL_API_KEY", "EMPTY"),
                      json_schema=os.environ.get("HINDSIGHT_LOCAL_JSON_SCHEMA", "0") == "1",
                      max_tokens=int(os.environ.get("HINDSIGHT_LOCAL_MAX_TOKENS", "1500")), retries=2)


def load_env(path: str = ".env") -> None:
    from . import safe_io
    try:
        lines = list(safe_io.iter_lines(path, suffixes=()))  # only the repo's own .env is allowed
    except (safe_io.UnsafePath, OSError):
        return
    try:
        if os.stat(path).st_mode & 0o077:  # keys must not be readable by other users of this Mac
            import sys
            print(f"hindsight: warning: {path} is readable by other users; run: chmod 600 {path}", file=sys.stderr)
    except OSError:
        pass
    for line in lines:
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("\"'"))
