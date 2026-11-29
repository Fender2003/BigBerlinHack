import pytest


@pytest.fixture(autouse=True)
def _isolate_lock(tmp_path, monkeypatch):
    """Tests never read the real data/auth.json (the user's 2-step lock); each test starts unlocked."""
    from hindsight import auth
    monkeypatch.setattr(auth, "AUTH_FILE", tmp_path / "auth-isolated.json")
    monkeypatch.setattr(auth, "SESSIONS_FILE", tmp_path / "sessions-isolated.json")


@pytest.fixture(autouse=True)
def _no_live_models(monkeypatch):
    """Tests never call the real local SQL model on :8082 or write to the real logs/ask.jsonl."""
    from hindsight import nl2sql
    monkeypatch.setattr(nl2sql, "available", lambda *a, **k: False)
    monkeypatch.setattr(nl2sql, "log", lambda event: None)
