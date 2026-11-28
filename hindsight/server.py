"""`hindsight serve`: a local, offline dashboard (stdlib http.server, no CDN, binds to 127.0.0.1 only)."""
from __future__ import annotations

import json
import secrets
from collections import defaultdict
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import parse_qs, urlparse

from . import agent_rules, analytics, coach, digest, store, voice
from .schema import DIMENSIONS

WEB = Path(__file__).resolve().parent / "web"


def summary(reviews: List[Dict[str, Any]]) -> Dict[str, Any]:
    projects: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"days": 0, "scores": defaultdict(list), "last": ""})
    for r in reviews:
        p = projects[r["project"]]
        p["days"] += 1
        p["last"] = max(p["last"], r["day"])
        for d in DIMENSIONS:
            s = (r["judgment"]["dimensions"].get(d) or {}).get("score")
            if isinstance(s, int):
                p["scores"][d].append(s)
    out = []
    for name, p in projects.items():
        avg = {d: round(sum(v) / len(v), 2) for d, v in p["scores"].items() if v}
        out.append({"project": name, "days": p["days"], "last": p["last"], "avg": avg})
    return {"projects": sorted(out, key=lambda x: x["last"], reverse=True), "dimensions": DIMENSIONS}


def selected_projects(reviews: List[Dict[str, Any]], settings: Dict[str, Any]) -> List[str]:
    """The user's chosen projects (shared by dashboard and VS Code); default: the 5 most recently active."""
    last: Dict[str, str] = {}
    for r in reviews:
        last[r["project"]] = max(last.get(r["project"], ""), r["day"])
    recent = sorted(last, key=lambda p: last[p], reverse=True)
    chosen = [p for p in settings.get("projects") or [] if p in last]
    return chosen or recent[:5]


def today(reviews: List[Dict[str, Any]], project: str | None = None, settings: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """ONE project's latest review: the requested project if it has reviews, else the most recent chosen project.
    Also returns the chosen projects (for the VS Code dropdown) and that project's 14-day score history."""
    t = date.today().isoformat()
    chosen = selected_projects(reviews, settings or {})
    have = {r["project"] for r in reviews}
    if project not in have:
        latest = max((r for r in reviews if r["project"] in chosen), key=lambda r: r["day"], default=None)
        project = latest["project"] if latest else None
    pool = [r for r in reviews if r["project"] == project]
    latest = pool[-1:] if pool else []
    history = [{"day": r["day"], "score": _day_score(r)} for r in pool][-14:]
    choices = [{"project": p, "last": max(r["day"] for r in reviews if r["project"] == p)} for p in chosen]
    if project and project not in chosen:
        choices.insert(0, {"project": project, "last": pool[-1]["day"]})
    return {"today": t, "is_today": bool(latest and latest[0]["day"] == t), "project": project,
            "reviews": latest, "history": history, "projects": choices}


def _day_score(r: Dict[str, Any]) -> int | None:
    o = store.overall(r["judgment"])
    return None if o is None else round(o * 20)


ALLOWED_HOSTS = {"127.0.0.1", "localhost", "[::1]"}
MAX_BODY = 2_000_000  # bytes, for the voice endpoint


def _csp(nonce: str) -> str:
    return ("default-src 'none'; "
            f"script-src 'nonce-{nonce}'; style-src 'unsafe-inline'; img-src 'self' data:; "
            "connect-src 'self'; media-src 'self' blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class Handler(BaseHTTPRequestHandler):
    """Read-only JSON API + one HTML page. Local only: other Host headers are refused (DNS-rebinding guard)."""
    reviews_path = store.REVIEWS
    labeled_path = store.LABELED
    runs_path = store.RUNS
    settings_path = store.SETTINGS
    server_version = "hindsight"
    sys_version = ""

    def log_message(self, fmt, *args):  # keep the terminal quiet
        pass

    def _send(self, body: bytes, ctype: str, status: int = 200, csp: str = "default-src 'none'; frame-ancestors 'none'"):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", csp)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.end_headers()
        self.wfile.write(body)

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").strip().lower()
        name = host.rsplit(":", 1)[0] if not host.startswith("[") else host.split("]")[0] + "]"
        if name not in ALLOWED_HOSTS:
            self._json({"error": "forbidden host"}, 403)
            return False
        return True

    def _same_origin(self) -> bool:
        """State-changing requests must come from our own page (blocks cross-site POSTs)."""
        origin = self.headers.get("Origin")
        if origin is None:
            return True  # same-origin fetches from older browsers / CLI tools
        try:
            o = urlparse(origin)
        except ValueError:
            return False
        return o.scheme == "http" and (o.hostname or "") in {"127.0.0.1", "localhost", "::1"}

    def do_POST(self):  # noqa: N802
        """Voice endpoints. Same-origin only, small bodies only."""
        if not self._host_ok():
            return
        if not self._same_origin():
            return self._json({"error": "cross-origin request refused"}, 403)
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY:
            return self._json({"error": "body too large"}, 413)
        body = self.rfile.read(length) if length else b""
        path = urlparse(self.path).path
        try:
            if path == "/api/settings":
                data = json.loads(body or b"{}")
                return self._json(store.save_settings({"projects": data.get("projects", [])}, self.settings_path))
            if path == "/api/rules/apply":
                data = json.loads(body or b"{}")
                written = agent_rules.apply_for_project(str(data.get("project", "")), str(data.get("file", "")),
                                                        [str(x) for x in data.get("rules", [])][:20],
                                                        store.load_reviews(self.reviews_path, self.labeled_path))
                return self._json({"written": str(written)})
            if path == "/api/ask":
                data = json.loads(body or b"{}")
                names = set(data.get("projects") or [])
                reviews = store.load_reviews(self.reviews_path, self.labeled_path)
                if names:
                    reviews = [r for r in reviews if r["project"] in names] or reviews
                return self._json({"answer": coach.answer(str(data.get("question", ""))[:300], reviews)})
            if path == "/api/speak":
                if not voice.enabled():
                    return self._json({"error": "voice not configured"}, 503)
                data = json.loads(body or b"{}")
                text = str(data.get("text", ""))
                if data.get("key"):
                    r = next((x for x in store.load_reviews(self.reviews_path, self.labeled_path) if x["key"] == data["key"]), None)
                    text = coach.review_script(r) if r else text
                return self._send(voice.speak(text), "audio/wav")
            if path == "/api/listen":
                if not voice.enabled():
                    return self._json({"error": "voice not configured"}, 503)
                if (self.headers.get("Content-Type") or "").split(";")[0] != "audio/wav":
                    return self._json({"error": "send audio/wav"}, 415)
                return self._json({"text": voice.transcribe(body)})
        except (ValueError, json.JSONDecodeError) as exc:
            return self._json({"error": f"bad request: {exc}"[:200]}, 400)
        except Exception as exc:  # noqa: BLE001 - upstream voice errors become a clean 502
            return self._json({"error": f"voice service error: {exc.__class__.__name__}"}, 502)
        return self._json({"error": "not found"}, 404)

    def do_HEAD(self):  # noqa: N802
        self._json({"error": "method not allowed"}, 405)

    def do_PUT(self):  # noqa: N802
        self._json({"error": "method not allowed"}, 405)

    do_DELETE = do_PATCH = do_PUT

    def _json(self, data: Any, status: int = 200):
        self._send(json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8", status)

    def do_GET(self):  # noqa: N802
        if not self._host_ok():
            return
        url = urlparse(self.path)
        q = parse_qs(url.query)
        reviews = store.load_reviews(self.reviews_path, self.labeled_path,
                                     include_teacher=q.get("teacher", ["1"])[0] != "0")
        if url.path in ("/", "/index.html"):
            nonce = secrets.token_urlsafe(16)
            html = (WEB / "index.html").read_text(encoding="utf-8").replace("<script>", f'<script nonce="{nonce}">')
            return self._send(html.encode(), "text/html; charset=utf-8", csp=_csp(nonce))
        if url.path == "/api/reviews":
            project = q.get("project", [None])[0]
            return self._json([r for r in reviews if project in (None, r["project"])])
        if url.path == "/api/summary":
            return self._json(summary(reviews))
        if url.path == "/api/today":
            return self._json(today(reviews, q.get("project", [None])[0], store.load_settings(self.settings_path)))
        if url.path == "/api/settings":
            st = store.load_settings(self.settings_path)
            return self._json({**st, "projects": selected_projects(reviews, st), "explicit": bool(st.get("projects"))})
        if url.path == "/api/insights":
            if not analytics.available():
                return self._json({"error": "chdb not installed (uv pip install chdb)"}, 503)
            names = [p for p in (q.get("projects", [""])[0] or "").split(",") if p][:200]
            return self._json(analytics.insights(reviews, names))
        if url.path == "/api/digest":
            names = set(p for p in (q.get("projects", [""])[0] or "").split(",") if p)
            pool = [r for r in reviews if r["project"] in names] or reviews if names else reviews
            d = digest.weekly(pool)
            return self._json({**d, "markdown": digest.markdown(d), "script": digest.script(d)})
        if url.path == "/api/rules":
            return self._json(agent_rules.for_project(q.get("project", [""])[0], reviews))
        if url.path == "/api/voice":
            return self._json({"gradium": voice.enabled()})
        if url.path == "/api/script":
            r = next((x for x in reviews if x["key"] == q.get("key", [""])[0]), None)
            return self._json({"text": coach.review_script(r) if r else ""})
        if url.path == "/api/runs":
            return self._json(store.load_runs(self.runs_path))
        return self._json({"error": "not found"}, 404)


def serve(host: str = "127.0.0.1", port: int = 8765) -> None:
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"Hindsight dashboard on http://{host}:{port}  (offline; Ctrl+C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
