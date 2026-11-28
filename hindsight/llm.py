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
                 max_tokens: int = 1500, json_schema: bool = True, temperature: float = 0.0):
        self.base_url = base_url.rstrip("/")
        self.model, self.api_key, self.timeout = model, api_key, timeout
        self.max_tokens, self.json_schema, self.temperature = max_tokens, json_schema, temperature

    def complete(self, messages: List[Dict[str, str]], response_format: Optional[Dict[str, Any]] = None) -> Reply:
        body: Dict[str, Any] = {"model": self.model, "messages": messages, "temperature": self.temperature,
                                "max_tokens": self.max_tokens}
        if response_format:
            body["response_format"] = response_format
        start = time.time()
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(f"{self.base_url}/chat/completions", json=body,
                               headers={"Authorization": f"Bearer {self.api_key}"})
            if resp.status_code == 400 and response_format and response_format.get("type") == "json_schema":
                body["response_format"] = {"type": "json_object"}
                resp = client.post(f"{self.base_url}/chat/completions", json=body,
                                   headers={"Authorization": f"Bearer {self.api_key}"})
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


def teacher() -> ChatClient:
    key = os.environ.get("NEBIUS_API_KEY") or os.environ.get("HINDSIGHT_TEACHER_API_KEY")
    if not key:
        raise SystemExit("Set NEBIUS_API_KEY (or HINDSIGHT_TEACHER_API_KEY) in .env to label with the teacher model.")
    return ChatClient(os.environ.get("HINDSIGHT_TEACHER_BASE_URL", "https://api.tokenfactory.nebius.com/v1"),
                      os.environ.get("HINDSIGHT_TEACHER_MODEL", "Qwen/Qwen3-235B-A22B-Instruct-2507"), key)


def local(model: Optional[str] = None, base_url: Optional[str] = None) -> ChatClient:
    return ChatClient(base_url or os.environ.get("HINDSIGHT_LOCAL_BASE_URL", "http://127.0.0.1:8080/v1"),
                      model or os.environ.get("HINDSIGHT_LOCAL_MODEL", "hindsight"),
                      os.environ.get("HINDSIGHT_LOCAL_API_KEY", "EMPTY"),
                      json_schema=os.environ.get("HINDSIGHT_LOCAL_JSON_SCHEMA", "0") == "1")


def load_env(path: str = ".env") -> None:
    if not os.path.exists(path):
        return
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("\"'"))
