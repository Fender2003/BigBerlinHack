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


# ---------------------------------------------------------------- live speech-to-text (Gradium streaming)
# The browser cannot send Gradium's x-api-key header on a WebSocket, so `hindsight serve` holds the stream: the page
# posts small 24 kHz 16-bit PCM chunks while you speak and gets the words recognised so far in each reply.

import base64 as _b64
import secrets as _secrets
import threading as _threading
import time as _time

STREAM_URL = os.environ.get("GRADIUM_STREAM_URL", "wss://api.gradium.ai/api/speech/asr")
LIVE_MAX_SECONDS = 60
LIVE_MAX_SESSIONS = 4
_FRAME = 3840  # 80 ms of 24 kHz 16-bit mono


class _Live:
    def __init__(self, ws):
        self.ws, self.words, self.done, self.error = ws, [], _threading.Event(), None
        self.started, self.bytes, self.lock = _time.time(), 0, _threading.Lock()
        self.reader = _threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        try:
            while True:
                msg = json.loads(self.ws.recv(timeout=LIVE_MAX_SECONDS + 10))
                kind = msg.get("type")
                if kind == "text" and msg.get("text"):
                    with self.lock:
                        self.words.append(msg["text"])
                elif kind == "error":
                    self.error = str(msg.get("message", "transcription failed"))[:200]
                    break
                elif kind == "end_of_stream":
                    break
        except Exception as exc:  # noqa: BLE001 - socket closed / timeout ends the session
            if not self.done.is_set() and self.error is None and "close" not in repr(exc).lower():
                self.error = exc.__class__.__name__
        finally:
            self.done.set()

    def text(self) -> str:
        with self.lock:
            return " ".join(" ".join(self.words).split())

    def close(self):
        import contextlib
        with contextlib.suppress(Exception):  # already closed by Gradium: nothing to clean up
            self.ws.close()


_LIVE: dict = {}
_LIVE_LOCK = _threading.Lock()


def _reap() -> None:
    now = _time.time()
    with _LIVE_LOCK:
        for sid in [k for k, s in _LIVE.items() if now - s.started > LIVE_MAX_SECONDS + 15]:
            _LIVE.pop(sid).close()


def live_start(language: str = "en") -> str:
    """Open a streaming transcription with Gradium. Returns a session id for live_feed / live_stop."""
    from websockets.sync.client import connect
    key = api_key()
    if not key:
        raise RuntimeError("GRADIUM_API_KEY is not set")
    _reap()
    with _LIVE_LOCK:
        if len(_LIVE) >= LIVE_MAX_SESSIONS:
            raise ValueError("too many open voice sessions")
    ws = connect(STREAM_URL, additional_headers={"x-api-key": key}, open_timeout=10, close_timeout=2)
    ws.send(json.dumps({"type": "setup", "model_name": "default", "input_format": "pcm",
                        "json_config": {"language": language}}))
    ready = json.loads(ws.recv(timeout=10))
    if ready.get("type") != "ready":
        ws.close()
        raise RuntimeError(str(ready.get("message", "Gradium did not accept the stream"))[:200])
    sid = _secrets.token_urlsafe(24)
    with _LIVE_LOCK:
        _LIVE[sid] = _Live(ws)
    return sid


def _session(sid: str) -> "_Live":
    with _LIVE_LOCK:
        s = _LIVE.get(sid or "")
    if s is None:
        raise ValueError("unknown or expired voice session")
    return s


def live_feed(sid: str, pcm: bytes) -> dict:
    """Send a chunk of 24 kHz 16-bit mono PCM; returns the words recognised so far."""
    s = _session(sid)
    if len(pcm) % 2:
        pcm = pcm[:-1]
    s.bytes += len(pcm)
    if s.bytes > LIVE_MAX_SECONDS * 48000 or _time.time() - s.started > LIVE_MAX_SECONDS:
        raise ValueError("voice question too long")
    if not s.done.is_set():
        for i in range(0, len(pcm), _FRAME):
            s.ws.send(json.dumps({"type": "audio", "audio": _b64.b64encode(pcm[i:i + _FRAME]).decode()}))
    return {"text": s.text(), "error": s.error}


def live_stop(sid: str, wait: float = 6.0) -> dict:
    """End the stream, wait for the last words, close it. Returns the final transcript."""
    s = _session(sid)
    try:
        if not s.done.is_set():
            s.ws.send(json.dumps({"type": "end_of_stream"}))
        s.done.wait(wait)
    finally:
        s.close()
        with _LIVE_LOCK:
            _LIVE.pop(sid, None)
    return {"text": s.text(), "error": s.error}
