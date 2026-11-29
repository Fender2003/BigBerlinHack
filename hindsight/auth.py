"""Optional two-factor lock for the dashboard: password + one-time code sent by SMS with the Vonage Verify API (v2).

Flow: trigger (opening the dashboard) -> password check -> Vonage sends a code (delivery) -> the server checks the
code with Vonage (verification) -> a 12-hour session cookie, or access denied (result).

Stored in data/auth.json (mode 600, git-ignored): a salted scrypt hash of the password, the phone number, and whether
the lock is on. Vonage credentials come from .env (VONAGE_API_KEY, VONAGE_API_SECRET). Fails closed: if Vonage is
unreachable, access is denied; `hindsight lock off` is the local recovery (whoever runs it already has the files).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from typing import Any, Dict, Optional, Tuple

import httpx

from . import safe_io
from .store import ROOT

AUTH_FILE = ROOT / "data" / "auth.json"
VERIFY_URL = os.environ.get("VONAGE_VERIFY_URL", "https://api.nexmo.com/v2/verify")
SESSION_TTL = 12 * 3600
SESSIONS_FILE = ROOT / "data" / "sessions.json"  # SHA-256 of live session tokens + expiry, so a restart keeps you in
PENDING_TTL = 5 * 60
MAX_PASSWORD_FAILS = 5      # per 10 minutes
MAX_CODE_TRIES = 3          # Vonage allows three tries per request
PHONE_RE = re.compile(r"^\d{8,15}$")  # E.164 digits without '+', as Vonage expects


# ---------------------------------------------------------------- stored config

def load() -> Dict[str, Any]:
    try:
        return json.loads(safe_io.read_text(AUTH_FILE))
    except (OSError, ValueError):
        return {}


def save(cfg: Dict[str, Any]) -> None:
    safe_io.write_text(AUTH_FILE, json.dumps(cfg, indent=1))
    os.chmod(AUTH_FILE, 0o600)


def enabled() -> bool:
    cfg = load()
    return bool(cfg.get("enabled") and cfg.get("password") and cfg.get("phone"))


def hash_password(password: str, salt: Optional[bytes] = None) -> Dict[str, Any]:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return {"algo": "scrypt", "n": 2 ** 14, "r": 8, "p": 1, "salt": salt.hex(), "hash": digest.hex()}


def check_password(password: str, stored: Dict[str, Any]) -> bool:
    if not stored or stored.get("algo") != "scrypt":
        return False
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(stored["salt"]), n=stored["n"], r=stored["r"],
                            p=stored["p"], dklen=32)
    return hmac.compare_digest(digest.hex(), stored["hash"])


def normalize_phone(phone: str) -> str:
    digits = re.sub(r"[\s()\-.]", "", phone or "")
    digits = digits[1:] if digits.startswith("+") else digits[2:] if digits.startswith("00") else digits
    if not PHONE_RE.match(digits):
        raise ValueError("phone must be an international number, e.g. +49 151 2345678")
    return digits


def masked(phone: str) -> str:
    return "+" + phone[:2] + " ••• •• " + phone[-3:]


# ---------------------------------------------------------------- Vonage Verify v2

class VerifyError(RuntimeError):
    pass


def _vonage_auth() -> Tuple[str, str]:
    key, secret = os.environ.get("VONAGE_API_KEY"), os.environ.get("VONAGE_API_SECRET")
    if not key or not secret:
        raise VerifyError("VONAGE_API_KEY / VONAGE_API_SECRET are not set in .env")
    return key, secret


def start_verification(phone: str, brand: str = "Hindsight", timeout: float = 15.0, _retry: bool = True) -> str:
    """Delivery step: Vonage sends a one-time code by SMS. Returns the request_id."""
    body = {"brand": brand, "code_length": 6, "channel_timeout": 300, "workflow": [{"channel": "sms", "to": phone}]}
    try:
        r = httpx.post(VERIFY_URL, json=body, auth=_vonage_auth(), timeout=timeout)
    except httpx.HTTPError as exc:
        raise VerifyError(f"could not reach Vonage ({exc.__class__.__name__})") from exc
    if r.status_code == 409 and _retry:
        # A code to this number is still pending (e.g. the server restarted and forgot it). Vonage names that request
        # in the conflict body: cancel it and send a fresh code once.
        stale = (_json(r) or {}).get("request_id")
        if stale and re.fullmatch(r"[0-9a-fA-F-]{8,64}", str(stale)):
            try:
                httpx.delete(f"{VERIFY_URL}/{stale}", auth=_vonage_auth(), timeout=timeout)
            except httpx.HTTPError:
                pass
            return start_verification(phone, brand, timeout, _retry=False)
        raise VerifyError("a code was sent less than 5 minutes ago; use that one or wait a few minutes")
    if r.status_code >= 400:
        raise VerifyError(_problem(r, "could not send the code"))
    return r.json()["request_id"]


def _json(r: httpx.Response) -> Optional[Dict[str, Any]]:
    try:
        return r.json()
    except ValueError:
        return None


def check_code(request_id: str, code: str, timeout: float = 15.0) -> str:
    """Verification step: 'ok', 'wrong' (try again) or 'dead' (expired / too many tries / unknown)."""
    if not re.fullmatch(r"\d{4,10}", code or ""):
        return "wrong"
    try:
        r = httpx.post(f"{VERIFY_URL}/{request_id}", json={"code": code}, auth=_vonage_auth(), timeout=timeout)
    except httpx.HTTPError as exc:
        raise VerifyError(f"could not reach Vonage ({exc.__class__.__name__})") from exc
    if r.status_code == 200 and (r.json() or {}).get("status") == "completed":
        return "ok"
    text = r.text.lower()
    if r.status_code in (404, 410) or "expired" in text or "not-found" in text or "not found" in text:
        return "dead"
    return "wrong"


def _problem(r: httpx.Response, default: str) -> str:
    try:
        d = r.json()
        return str(d.get("title") or d.get("detail") or default)[:160]
    except ValueError:
        return default


# ---------------------------------------------------------------- sessions (in memory, per server process)

class Gate:
    """Pending logins and sessions. Tokens are random 256-bit values; only their SHA-256 is kept."""

    def __init__(self, path=None):
        self.lock = threading.Lock()
        self.pending: Dict[str, Dict[str, Any]] = {}
        self.path = path
        self.sessions: Dict[str, float] = self._load()
        self.fails: list = []

    def _file(self):
        return self.path or SESSIONS_FILE

    def _load(self) -> Dict[str, float]:
        """Sessions survive a server restart (only token hashes are stored; expired ones are dropped)."""
        try:
            data = json.loads(safe_io.read_text(self._file()))
        except (OSError, ValueError):
            return {}
        now = time.time()
        return {k: float(v) for k, v in data.items()
                if isinstance(k, str) and re.fullmatch(r"[0-9a-f]{64}", k) and isinstance(v, (int, float)) and v > now}

    def _save(self) -> None:
        """Call with self.lock held."""
        now = time.time()
        live = {k: v for k, v in self.sessions.items() if v > now}
        try:
            safe_io.write_text(self._file(), json.dumps(live))
            os.chmod(self._file(), 0o600)
        except (OSError, ValueError):
            pass

    @staticmethod
    def _h(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def password(self, password: str, start=None) -> Tuple[int, Dict[str, Any], Optional[str]]:
        """Step 1. Returns (status, body, pending_token)."""
        start = start or globals()["start_verification"]
        now = time.time()
        with self.lock:
            self.fails = [t for t in self.fails if now - t < 600]
            if len(self.fails) >= MAX_PASSWORD_FAILS:
                return 429, {"error": "Too many attempts. Try again in a few minutes."}, None
        cfg = load()
        if not check_password(password or "", cfg.get("password") or {}):
            with self.lock:
                self.fails.append(now)
            return 401, {"error": "Wrong password."}, None
        try:
            request_id = start(cfg["phone"])
        except VerifyError as exc:
            return 502, {"error": f"Could not send the code: {exc}"}, None
        token = secrets.token_urlsafe(32)
        with self.lock:
            self.pending[self._h(token)] = {"request_id": request_id, "tries": 0, "until": now + PENDING_TTL}
        return 200, {"sent_to": masked(cfg["phone"])}, token

    def code(self, pending_token: str, code: str, check=None) -> Tuple[int, Dict[str, Any], Optional[str]]:
        """Step 2. Returns (status, body, session_token)."""
        check = check or globals()["check_code"]
        key = self._h(pending_token or "")
        with self.lock:
            p = self.pending.get(key)
            if not p or p["until"] < time.time():
                self.pending.pop(key, None)
                return 401, {"error": "Login expired. Start again.", "restart": True}, None
            p["tries"] += 1
            tries = p["tries"]
        try:
            result = check(p["request_id"], code)
        except VerifyError as exc:
            return 502, {"error": f"Could not check the code: {exc}"}, None
        if result == "ok":
            session = secrets.token_urlsafe(32)
            with self.lock:
                self.pending.pop(key, None)
                self.sessions[self._h(session)] = time.time() + SESSION_TTL
                self._save()
            return 200, {"ok": True}, session
        if result == "dead" or tries >= MAX_CODE_TRIES:
            with self.lock:
                self.pending.pop(key, None)
            return 401, {"error": "Access denied. Too many wrong codes or the code expired.", "restart": True}, None
        return 401, {"error": f"Wrong code. {MAX_CODE_TRIES - tries} attempt(s) left."}, None

    def valid(self, session_token: Optional[str]) -> bool:
        if not session_token:
            return False
        key = self._h(session_token)
        with self.lock:
            until = self.sessions.get(key)
            if until and until > time.time():
                return True
            self.sessions.pop(key, None)
        return False

    def logout(self, session_token: Optional[str]) -> None:
        with self.lock:
            self.sessions.pop(self._h(session_token or ""), None)
            self._save()


GATE = Gate()
