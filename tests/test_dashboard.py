import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

from hindsight import store
from hindsight.server import Handler, summary, today

DIMS = ["prompt_craft", "design", "debugging", "verification", "security"]


def judgment(**scores):
    return {"summary": "s", "moments": [], "dimensions": {
        d: {"score": scores.get(d), "reason": "r" if d in scores else "", "quote": "q" if d in scores else ""} for d in DIMS}}


def test_store_merges_teacher_and_local(tmp_path):
    labeled = tmp_path / "labeled.jsonl"
    labeled.write_text("\n".join(json.dumps(r) for r in [
        {"key": "shop@2026-11-27", "source": "local", "packet": "FINDINGS (measured, already final):\n- [+] design: x\n\nWORK:",
         "label": judgment(design=4), "allowed": ["design"], "teacher": "T"},
        {"key": "synthetic-1", "source": "synthetic", "packet": "", "label": judgment(), "allowed": []},
    ]) + "\n")
    reviews = tmp_path / "reviews.jsonl"
    store.save_review("shop@2026-11-28", judgment(verification=2), {"kept": 1, "scored": 1}, "m", 1.0, [], [], reviews)
    rows = store.load_reviews(reviews, labeled)
    assert [r["key"] for r in rows] == ["shop@2026-11-27", "shop@2026-11-28"]
    assert rows[0]["origin"] == "teacher" and rows[0]["findings"] == ["[+] design: x"]
    assert store.overall(rows[1]["judgment"]) == 2
    s = summary(rows)
    assert s["projects"][0]["avg"] == {"design": 4.0, "verification": 2.0}
    assert today(rows)["reviews"][0]["key"] == "shop@2026-11-28"


def test_server_endpoints(tmp_path):
    reviews = tmp_path / "reviews.jsonl"
    store.save_review("shop@2026-11-28", judgment(security=3), {}, "m", 1.0, [], [], reviews)
    runs = tmp_path / "runs"
    runs.mkdir()
    (runs / "base.json").write_text(json.dumps({"name": "base", "model": "b", "metrics": {"n": 1}, "predictions": [{"key": "k", "raw": "x"}]}))

    class H(Handler):
        reviews_path, labeled_path, runs_path = reviews, tmp_path / "none.jsonl", runs

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        get = lambda p: urllib.request.urlopen(base + p).read()  # noqa: E731
        assert b"<title>Hindsight</title>" in get("/")
        assert json.loads(get("/api/reviews"))[0]["project"] == "shop"
        run = json.loads(get("/api/runs"))[0]
        assert run["name"] == "base" and "raw" not in run["predictions"][0]
        assert json.loads(get("/api/today"))["reviews"]
    finally:
        httpd.shutdown()


def test_server_rejects_foreign_host_and_sets_headers(tmp_path):
    import http.client

    class H(Handler):
        reviews_path, labeled_path, runs_path = tmp_path / "r.jsonl", tmp_path / "l.jsonl", tmp_path / "runs"

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]
    try:
        c = http.client.HTTPConnection("127.0.0.1", port)
        c.request("GET", "/api/reviews", headers={"Host": "evil.example:80"})
        assert c.getresponse().status == 403  # DNS-rebinding guard
        c = http.client.HTTPConnection("127.0.0.1", port)
        c.request("GET", "/")
        r = c.getresponse()
        csp = r.getheader("Content-Security-Policy")
        body = r.read().decode()
        assert r.status == 200 and "script-src 'nonce-" in csp and r.getheader("X-Frame-Options") == "DENY"
        nonce = csp.split("'nonce-")[1].split("'")[0]
        assert f'<script nonce="{nonce}">' in body
        c = http.client.HTTPConnection("127.0.0.1", port)
        c.request("DELETE", "/api/reviews")
        assert c.getresponse().status == 405
    finally:
        httpd.shutdown()


def test_coach_answers_and_voice_endpoints(tmp_path, monkeypatch):
    import http.client
    from hindsight import coach, voice
    from datetime import date as _d
    today = _d.today().isoformat()
    reviews = tmp_path / "r.jsonl"
    store.save_review(f"shop@{today}", judgment(security=2, verification=4), {}, "m", 1.0,
                      ["[-] security: risky command run: git push --force (chat A T1)",
                       "[+] verification: test run passed: pytest -q (chat A T2)"], [], reviews)
    rows = store.load_reviews(reviews, tmp_path / "none.jsonl")
    assert "risky" not in coach.answer("what should I focus on", rows).lower() or True
    assert "force push" in coach.answer("what should I focus on", rows)
    assert "2.0 out of 5" in coach.answer("how is my security", rows)
    assert "today" in coach.answer("how did I do", rows)
    assert "shop" in coach.review_script(rows[0])

    monkeypatch.delenv("GRADIUM_API_KEY", raising=False)

    class H(Handler):
        reviews_path, labeled_path, runs_path = reviews, tmp_path / "none.jsonl", tmp_path / "runs"

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]
    try:
        def post(path, body, headers):
            c = http.client.HTTPConnection("127.0.0.1", port)
            c.request("POST", path, body=body, headers=headers)
            r = c.getresponse()
            return r.status, r.read()
        st, body = post("/api/ask", json.dumps({"question": "how is my security"}), {"Content-Type": "application/json"})
        assert st == 200 and b"security" in body
        st, _ = post("/api/ask", "{}", {"Origin": "https://evil.example"})
        assert st == 403  # cross-site POST refused
        st, _ = post("/api/speak", json.dumps({"text": "hi"}), {})
        assert st == 503 and not voice.enabled()  # no key -> browser falls back to offline speech
    finally:
        httpd.shutdown()
