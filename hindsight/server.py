"""`hindsight serve`: a local, offline dashboard (stdlib http.server, no CDN, binds to 127.0.0.1 only)."""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import parse_qs, urlparse

from . import store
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


def today(reviews: List[Dict[str, Any]], project: str | None = None) -> Dict[str, Any]:
    """Today's reviews (optionally one project's); if none, the latest review (of that project if it has any)."""
    t = date.today().isoformat()
    pool = [r for r in reviews if r["project"] == project] if project else reviews
    if project and not pool:
        pool = reviews
        project = None
    todays = [r for r in pool if r["day"] == t]
    latest = todays or (pool[-1:] if pool else [])
    history = [{"day": r["day"], "score": _day_score(r)} for r in pool][-14:] if project else []
    return {"today": t, "is_today": bool(todays), "project": project, "reviews": latest, "history": history}


def _day_score(r: Dict[str, Any]) -> int | None:
    o = store.overall(r["judgment"])
    return None if o is None else round(o * 20)


class Handler(BaseHTTPRequestHandler):
    reviews_path = store.REVIEWS
    labeled_path = store.LABELED
    runs_path = store.RUNS

    def log_message(self, fmt, *args):  # keep the terminal quiet
        pass

    def _send(self, body: bytes, ctype: str, status: int = 200):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data: Any, status: int = 200):
        self._send(json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8", status)

    def do_GET(self):  # noqa: N802
        url = urlparse(self.path)
        q = parse_qs(url.query)
        reviews = store.load_reviews(self.reviews_path, self.labeled_path,
                                     include_teacher=q.get("teacher", ["1"])[0] != "0")
        if url.path in ("/", "/index.html"):
            return self._send((WEB / "index.html").read_bytes(), "text/html; charset=utf-8")
        if url.path == "/api/reviews":
            project = q.get("project", [None])[0]
            return self._json([r for r in reviews if project in (None, r["project"])])
        if url.path == "/api/summary":
            return self._json(summary(reviews))
        if url.path == "/api/today":
            return self._json(today(reviews, q.get("project", [None])[0]))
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
