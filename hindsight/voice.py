"""Optional voice for the dashboard via Gradium (https://gradium.ai): text-to-speech and speech-to-text.

The browser never sees the API key: it talks to `hindsight serve`, which calls Gradium's REST API with
`GRADIUM_API_KEY` from .env. Only short, already-redacted review text (or the user's spoken question) is sent.
Without a key the dashboard falls back to the browser's built-in, offline speech synthesis.
"""
from __future__ import annotations

import json
import os
from typing import Optional

import httpx

BASE = os.environ.get("GRADIUM_BASE_URL", "https://api.gradium.ai/api")
DEFAULT_VOICE = "Bla6SbVMczYnOhfK"  # Marlowe, en-US
MAX_TTS_CHARS = 700  # TTS costs 1 credit per character
MAX_AUDIO_BYTES = 2_000_000  # ~40 s of 24 kHz mono 16-bit WAV


def api_key() -> Optional[str]:
    return os.environ.get("GRADIUM_API_KEY") or None


def enabled() -> bool:
    return api_key() is not None


def speak(text: str, timeout: float = 30.0) -> bytes:
    """Text -> WAV bytes."""
    key = api_key()
    if not key:
        raise RuntimeError("GRADIUM_API_KEY is not set")
    text = " ".join(text.split())[:MAX_TTS_CHARS]
    if not text:
        raise ValueError("empty text")
    body = {"text": text, "voice_id": os.environ.get("HINDSIGHT_VOICE_ID", DEFAULT_VOICE),
            "output_format": "wav", "only_audio": True}
    resp = httpx.post(f"{BASE}/speech/tts", json=body, headers={"x-api-key": key}, timeout=timeout)
    resp.raise_for_status()
    return resp.content


def transcribe(wav: bytes, language: str = "en", timeout: float = 30.0) -> str:
    """WAV bytes -> text."""
    key = api_key()
    if not key:
        raise RuntimeError("GRADIUM_API_KEY is not set")
    if not wav or len(wav) > MAX_AUDIO_BYTES:
        raise ValueError("audio missing or too long")
    params = {"input_format": "wav", "json_config": json.dumps({"language": language})}
    resp = httpx.post(f"{BASE}/speech/asr", params=params, content=wav,
                      headers={"x-api-key": key, "Content-Type": "audio/wav"}, timeout=timeout)
    resp.raise_for_status()
    words = []
    for line in resp.text.splitlines():
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if msg.get("type") == "text" and msg.get("text"):
            words.append(msg["text"])
        elif msg.get("type") == "error":
            raise RuntimeError(str(msg.get("message", "transcription failed"))[:200])
    return " ".join(" ".join(words).split())
