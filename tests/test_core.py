import json
from datetime import date, datetime, timezone

from hindsight.dataset import allowed_from_text, split, to_example
from hindsight.evaluate import metrics
from hindsight.ingest import Day
from hindsight.ingest.codex import parse_patch
from hindsight.ingest.common import clean_prompt
from hindsight.models import Chat, Command, Edit, Turn
from hindsight.packet import build
from hindsight.redact import redact
from hindsight.schema import extract_json, schema_errors, verify


def make_day():
    ts = datetime(2026, 11, 28, 10, tzinfo=timezone.utc)
    t0 = Turn(0, "Add a login endpoint that must validate the password and return 401 on bad credentials; "
                 "it should rate limit and we need tests for the edge case of empty passwords too please", ts)
    t0.edits.append(Edit("app/auth.py", 60, 2, "def login(user, password):\n    if not password:\n        raise Unauthorized()"))
    t0.commands.append(Command("pytest -q tests/test_auth.py", 1, True, "1 failed"))
    t1 = Turn(1, "fix it", ts)
    t1.commands.append(Command("pytest -q", 0, False, "5 passed"))
    t1.agent_text = "Fixed the empty-password branch; all 5 tests pass now."
    return Day("shop", date(2026, 11, 28), [Chat("s1", "claude", "/x/shop", [t0, t1])])


def test_packet_and_contract_roundtrip():
    p = build(make_day())
    assert p.text.startswith("SCORE ONLY:")
    assert allowed_from_text(p.text) == p.allowed
    assert "verification" in p.allowed and "security" in p.allowed
    good = {"summary": "Login endpoint added.", "moments": [],
            "dimensions": {d: {"score": None, "reason": "", "quote": ""} for d in
                           ["prompt_craft", "design", "debugging", "verification", "security"]}}
    good["dimensions"]["verification"] = {"score": 4, "reason": "tests rerun", "quote": "pytest -q -> ok"}
    good["dimensions"]["prompt_craft"] = {"score": 5, "reason": "x", "quote": "not in the packet at all here"}
    assert schema_errors(good) == []
    checked = verify(good, p.text, p.allowed)
    assert checked["judgment"]["dimensions"]["verification"]["score"] == 4
    assert checked["judgment"]["dimensions"]["prompt_craft"]["score"] is None
    assert checked["stats"]["dropped_bad_quote"] == 1


def test_not_allowed_dimension_dropped():
    text = "SCORE ONLY: prompt_craft\n\nDEV: \"please add retries to the client\""
    data = {"summary": "", "moments": [], "dimensions": {
        "prompt_craft": {"score": 3, "reason": "", "quote": "please add retries to the client"},
        "design": {"score": 2, "reason": "", "quote": "please add retries to the client"},
        "debugging": {"score": None, "reason": "", "quote": ""},
        "verification": {"score": None, "reason": "", "quote": ""},
        "security": {"score": None, "reason": "", "quote": ""}}}
    out = verify(data, text, allowed_from_text(text))
    assert out["judgment"]["dimensions"]["design"]["score"] is None
    assert out["stats"]["dropped_not_allowed"] == 1


def test_extract_json_handles_fences_and_think():
    assert extract_json("<think>hmm</think>```json\n{\"a\": 1}\n```") == {"a": 1}


def test_redact():
    fake_key = "sk" + "-" + "x" * 22  # built at runtime: not a real credential
    s = redact(f"export OPENAI_API_KEY={fake_key} and mail me at a.b@c.de")
    assert fake_key not in s and "[EMAIL]" in s


def test_clean_prompt_drops_harness_messages():
    assert clean_prompt("<task-notification>x</task-notification>") == ""
    assert clean_prompt("<system-reminder>r</system-reminder>hello") == "hello"


def test_parse_patch():
    edits = parse_patch("*** Begin Patch\n*** Add File: a.py\n+x = 1\n+y = 2\n*** Update File: b.py\n-old\n+new\n*** End Patch")
    assert [(e.path, e.added, e.removed, e.created) for e in edits] == [("a.py", 2, 0, True), ("b.py", 1, 1, False)]


def test_export_and_metrics():
    p = build(make_day())
    label = {"summary": "s", "moments": [], "dimensions": {
        "prompt_craft": {"score": 4, "reason": "", "quote": ""}, "design": {"score": None, "reason": "", "quote": ""},
        "debugging": {"score": 2, "reason": "", "quote": ""}, "verification": {"score": 4, "reason": "", "quote": ""},
        "security": {"score": None, "reason": "", "quote": ""}}}
    row = {"key": "k", "packet": p.text, "allowed": p.allowed, "label": label}
    ex = to_example(row)
    assert ex["messages"][0]["role"] == "user" and json.loads(ex["messages"][1]["content"]) == label
    pred = {"key": "k", "json_ok": True, "schema_ok": True, "seconds": 1.0,
            "stats": {"scored": 2, "kept": 2}, "judgment": {**label, "dimensions": {
                **label["dimensions"], "debugging": {"score": 4, "reason": "", "quote": ""},
                "verification": {"score": None, "reason": "", "quote": ""}}}}
    m = metrics([row], [pred])
    assert m["coverage"] == round(2 / 3, 3) and m["within1"] == 0.5
    train, test = split([{"key": str(i), "source": "local"} for i in range(10)], 0.3)
    assert len(test) == 3 and len(train) == 7


def test_practice_findings_and_secret_fix():
    from hindsight.signals import find
    ts = datetime(2026, 11, 28, 10, tzinfo=timezone.utc)
    t0 = Turn(0, "add a cache layer for the search endpoint", ts)
    t0.tools.append("ExitPlanMode")
    t0.edits += [Edit("tests/test_cache.py", 20, 0, "def test_hit(): ..."), Edit("app/cache.py", 230, 0, "class Cache: ...")]
    t1 = Turn(1, "ok", ts)
    t2 = Turn(2, "no, don't use a global dict because it leaks between tenants; run the tests after", ts, images=1)
    t2.commands.append(Command("pytest -q", 0, False, "3 passed"))
    msgs = [f.message for f in find([Chat("s", "claude", "/x/app", [t0, t1, t2])])]
    assert "used plan mode before letting the agent edit" in msgs
    assert "wrote/updated the test before the code (test-first)" in msgs
    assert any(m.startswith("accepted a 250-line change with a bare") for m in msgs)
    assert "corrected the agent and explained why" in msgs
    assert "gave the agent a check to run and it ran commands" in msgs
    assert any("screenshot" in m for m in msgs)
    from hindsight.redact import has_secret
    assert not has_secret("max_output_tokens=4000") and has_secret("OPENAI_API_" + "KEY=" + "q" * 11)


def test_analytics_rows_and_read_only_guard():
    import pytest
    from hindsight import analytics
    rev = {"key": "a@2026-11-28", "project": "a", "day": "2026-11-28", "origin": "teacher", "model": "m",
           "judgment": {"summary": "s", "moments": [], "dimensions": {d: {"score": 4 if d == "design" else None}
                        for d in ["prompt_craft", "design", "debugging", "verification", "security"]}},
           "findings": ["[-] verification: 120 lines changed today and no test run recorded"], "day_stats": {"turns": 3}}
    revs, finds = analytics._rows([rev])
    assert revs[0]["day_score"] == 80 and revs[0]["design"] == 4 and revs[0]["turns"] == 3
    assert finds[0]["kind"] == "N lines changed today and no test run recorded" and finds[0]["positive"] == 0
    for bad in ["DROP TABLE reviews", "SELECT 1; DROP TABLE reviews", "INSERT INTO reviews VALUES (1)"]:
        with pytest.raises(ValueError):
            analytics.run_sql(bad, [])
    assert analytics._param("a\\b\nc") == "a\\\\b\\nc"


def test_editor_signals_become_findings(tmp_path):
    from hindsight import editor
    d = make_day()
    d.chats[0].cwd = "/x/shop"
    (tmp_path / f"{d.day.isoformat()}.jsonl").write_text("\n".join(json.dumps(e) for e in [
        {"type": "view", "ws": "/x/shop", "file": "app/other.py", "seconds": 40},
        {"type": "human_edit", "ws": "/x/shop", "file": "app/auth.py", "lines": 3},
        {"type": "diagnostics", "ws": "/x/shop", "errors": 2, "warnings": 0},
        {"type": "view", "ws": "/elsewhere", "file": "app/auth.py", "seconds": 99},
    ]))
    for c in d.chats:
        for t in c.turns:
            for e in t.edits:
                e.path = "/x/shop/" + e.path
    out = editor.findings(d.chats, d.day, tmp_path)
    msgs = [m for _, _, m in out]
    assert any(m.startswith("never opened 1 file(s) the agent changed (auth.py)") for m in msgs)
    assert "edited the agent's code by hand in 1 file(s)" in msgs
    assert "editor showed 2 error(s) at the end of the day" in msgs
    assert editor.findings(d.chats, date(2020, 1, 1), tmp_path) == []  # no tracking that day -> nothing


def test_agent_rules_suggest_and_apply(tmp_path):
    import pytest
    from hindsight import agent_rules
    rev = lambda day, fs: {"key": f"p@{day}", "project": "p", "day": day, "judgment": {"dimensions": {}}, "findings": fs}  # noqa: E731
    reviews = [rev("2026-11-26", ["[-] design: one turn changed 450 lines (hard to review) (chat A T1)",
                                  "[+] verification: test run passed: cd app && .venv/bin/python -m pytest -q (chat A T2)"]),
               rev("2026-11-27", ["[-] design: one turn changed 600 lines (hard to review) (chat A T0)",
                                  "[-] security: risky command run: git push --force (chat A T3)"])]
    assert agent_rules.test_command(reviews) == ".venv/bin/python -m pytest -q"
    rules = agent_rules.suggest(reviews)
    assert [r["principle"] for r in rules] == ["Small changes", "Safe commands"]
    (tmp_path / "CLAUDE.md").write_text("# My project\nKeep this line.\n")
    agent_rules.apply(str(tmp_path), "CLAUDE.md", rules)
    agent_rules.apply(str(tmp_path), "CLAUDE.md", rules[:1])  # second run replaces the block
    text = (tmp_path / "CLAUDE.md").read_text()
    assert text.startswith("# My project\nKeep this line.\n") and text.count(agent_rules.START) == 1
    assert "Keep changes small" in text and "destructive commands" not in text
    with pytest.raises(ValueError):
        agent_rules.apply(str(tmp_path), "../evil.md", rules)


def test_weekly_digest():
    from datetime import date as D
    from hindsight import digest
    def rev(day, p, sec, fs, tests=0):
        return {"key": f"x@{day}", "project": "x", "day": day, "findings": fs,
                "day_stats": {"lines_changed": 50, "test_runs": tests},
                "judgment": {"summary": "", "dimensions": {"prompt_craft": {"score": p}, "security": {"score": sec}}}}
    rs = [rev("2026-11-18", 3, 3, []), rev("2026-11-26", 4, 2, ["[-] security: risky command run: rm -rf x (chat A T1)"]),
          rev("2026-11-27", 4, 2, ["[-] security: risky command run: git push --force (chat A T2)"], tests=1)]
    d = digest.weekly(rs, D(2026, 11, 28))
    assert d["weakest"] == "security" and d["improved"] == "prompt_craft" and d["slipped"] == "security"
    assert d["top_mistake"]["kind"] == "risky command run" and d["top_mistake"]["times"] == 2
    assert d["testing"] == {"tested": 1, "coding": 2, "tested_last": 0, "coding_last": 1}
    assert "Zero destructive commands" in d["goal"]["text"]
    assert "Where you are lacking" in digest.markdown(d) and "goal for next week" in digest.script(d)


def test_safe_io_refuses_paths_outside_hindsight(tmp_path):
    import pytest
    from hindsight import safe_io
    ok = safe_io.write_text(tmp_path / "x.jsonl", "{}\n")
    assert safe_io.read_jsonl(ok) == [{}]
    for bad in ["/etc/passwd", "/etc/hosts.json", str(tmp_path / "x.sh"), "~/.ssh/id_rsa", "data/../../../etc/x.json"]:
        with pytest.raises(safe_io.UnsafePath):
            safe_io.check(bad)
    (tmp_path / "link.json").symlink_to("/etc/hosts")
    with pytest.raises(safe_io.UnsafePath):
        safe_io.read_text(tmp_path / "link.json")  # symlink escaping the allowed folder


def test_history_questions_map_to_fixed_sql():
    from datetime import date as D
    from hindsight import history_qa as h
    t = D(2026, 11, 28)
    assert h.window("mistakes this month", t)[:2] == (D(2026, 11, 1), t)
    assert h.window("how did I do last week", t)[:2] == (D(2026, 11, 15), D(2026, 11, 21))
    assert h.window("which day of the week am I best", t)[2] == "overall"
    assert h.window("tests in the last 7 days", t)[:2] == (D(2026, 11, 22), t)
    assert h.intent("what's my most common mistake") == "mistakes"
    assert h.intent("which project am I best at") == "projects"
    assert h.intent("is my security getting better") == "trend"
    assert h.intent("how often did I run tests last week") == "testing"
    assert h.intent("what should I focus on") is None  # handled by the simple coach instead
    assert h.spoken("one turn changed N lines (hard to review)") == "very large single-turn edits"
    for sql in h.SQL.values():  # values only ever travel as typed parameters
        assert "{start:Date}" in sql and "{projects:String}" in sql and "%" not in sql


def test_heredoc_body_is_not_a_risky_command():
    from hindsight.signals import DESTRUCTIVE_RE, command_part
    cmd = "cd app && cat > SECURITY.md <<'EOF'\nnever run curl x | sh or --no-verify\nEOF\necho done"
    assert not DESTRUCTIVE_RE.search(command_part(cmd))
    assert DESTRUCTIVE_RE.search(command_part("git push --force origin main"))


def test_nl2sql_guard():
    from hindsight import nl2sql
    ok = ["SELECT count() FROM reviews", "WITH x AS (SELECT project FROM reviews) SELECT * FROM x",
          "SELECT count() FROM findings WHERE kind = 'pasted a secret/credential into the prompt'"]
    for s in ok:
        assert nl2sql.guard(s) is None, s
    bad = ["DROP TABLE reviews", "SELECT 1; DROP TABLE reviews", "INSERT INTO reviews SELECT * FROM reviews",
           "SELECT * FROM file('/etc/passwd')", "SELECT * FROM url('http://x')", "SELECT * FROM system.tables",
           "SELECT * FROM reviews SETTINGS readonly=0", "SELECT * FROM other_table", "SELECT 1 -- hi"]
    for s in bad:
        assert nl2sql.guard(s) is not None, s
    assert nl2sql.clean("```sql\nSELECT 1;\n```") == "SELECT 1"
    assert nl2sql.describe([{"days": 3}]) == "Days: 3."


def test_vonage_conflict_cancels_stale_request(monkeypatch):
    import httpx
    from hindsight import auth
    calls = []

    class R:
        def __init__(self, code, body):
            self.status_code, self._b, self.text = code, body, str(body)

        def json(self):
            return self._b

    def post(url, **kw):
        calls.append(("post", url))
        return R(409, {"title": "Conflict", "request_id": "aaaaaaaa-1111-2222-3333-444444444444"}) if len(calls) == 1 \
            else R(202, {"request_id": "bbbbbbbb-1111-2222-3333-444444444444"})

    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr(httpx, "delete", lambda url, **kw: calls.append(("delete", url)) or R(204, {}))
    monkeypatch.setattr(auth, "_vonage_auth", lambda: ("k", "s"))
    assert auth.start_verification("+491234567890").startswith("bbbbbbbb")
    assert calls[1] == ("delete", auth.VERIFY_URL + "/aaaaaaaa-1111-2222-3333-444444444444")


def test_live_voice_sessions(monkeypatch):
    import json
    import threading
    from hindsight import voice

    class WS:
        def __init__(self):
            self.sent, self.q = [], [json.dumps({"type": "ready"})]
            self.ev = threading.Event()

        def send(self, m):
            self.sent.append(json.loads(m))
            if self.sent[-1]["type"] == "audio":
                self.q.append(json.dumps({"type": "text", "text": "hello"}))
                self.ev.set()
            if self.sent[-1]["type"] == "end_of_stream":
                self.q.append(json.dumps({"type": "end_of_stream"}))
                self.ev.set()

        def recv(self, timeout=None):
            while not self.q:
                self.ev.wait(timeout or 1)
                self.ev.clear()
            return self.q.pop(0)

        def close(self):
            pass

    ws = WS()
    import websockets.sync.client as wsc
    monkeypatch.setattr(wsc, "connect", lambda *a, **k: ws)
    monkeypatch.setenv("GRADIUM_API_KEY", "test")
    sid = voice.live_start()
    voice.live_feed(sid, b"\x00\x01" * 100)
    assert voice.live_stop(sid)["text"] == "hello"
    assert ws.sent[0]["type"] == "setup" and ws.sent[-1]["type"] == "end_of_stream"
    import pytest
    with pytest.raises(ValueError):
        voice.live_feed(sid, b"\x00\x00")


def test_login_survives_restart(tmp_path, monkeypatch):
    from hindsight import auth
    monkeypatch.setattr(auth, "SESSIONS_FILE", tmp_path / "sessions.json")
    auth.save({"password": auth.hash_password("pw"), "phone": "491234567890"})
    g = auth.Gate()
    _, _, pending = g.password("pw", start=lambda phone: "req-1")
    _, _, session = g.code(pending, "123456", check=lambda rid, code: "ok")
    assert g.valid(session)
    assert auth.Gate().valid(session)          # a new server process still accepts it
    assert session not in (tmp_path / "sessions.json").read_text()  # only the hash is on disk
    g2 = auth.Gate()
    g2.logout(session)
    assert not auth.Gate().valid(session)


def test_mcp_protocol():
    import io
    import json
    from hindsight import mcp_server
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "hindsight_principles", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "nope", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 5, "method": "nope"}]
    out = io.StringIO()
    mcp_server.serve(io.StringIO("\n".join(json.dumps(m) for m in msgs) + "\nnot json\n"), out)
    rs = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [r["id"] for r in rs] == [1, 2, 3, 4, 5, None]          # the notification gets no reply
    assert rs[0]["result"]["protocolVersion"] == "2025-06-18" and "tools" in rs[0]["result"]["capabilities"]
    names = {t["name"] for t in rs[1]["result"]["tools"]}
    assert {"hindsight_check", "hindsight_today", "hindsight_ask", "hindsight_rules"} <= names
    assert all("inputSchema" in t and "fn" not in t for t in rs[1]["result"]["tools"])
    assert "Verification" in rs[2]["result"]["content"][0]["text"] and rs[2]["result"]["isError"] is False
    assert rs[3]["error"]["code"] == -32602 and rs[4]["error"]["code"] == -32601 and rs[5]["error"]["code"] == -32700


def test_skills_are_valid():
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "skills"
    names = sorted(p.name for p in root.iterdir() if p.is_dir())
    assert len(names) >= 6
    for n in names:
        text = (root / n / "SKILL.md").read_text()
        m = re.match(r"^---\nname: (.+)\ndescription: (.+)\n---\n", text)
        assert m, n
        assert m.group(1) == n and re.fullmatch(r"[a-z0-9-]{1,64}", n)
        assert 40 < len(m.group(2)) <= 1024


def test_env_permission_warning(tmp_path, monkeypatch, capsys):
    import os
    from hindsight import llm, safe_io
    env = tmp_path / ".env"
    env.write_text("HS_TEST_KEY=abc\n")
    monkeypatch.setattr(safe_io, "iter_lines", lambda path, **k: iter(open(path).read().splitlines()))
    os.chmod(env, 0o644)
    llm.load_env(str(env))
    assert "chmod 600" in capsys.readouterr().err
    os.chmod(env, 0o600)
    llm.load_env(str(env))
    assert "chmod 600" not in capsys.readouterr().err
