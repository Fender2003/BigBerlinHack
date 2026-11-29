import pytest


@pytest.fixture(autouse=True)
def _isolate_lock(tmp_path, monkeypatch):
    """Tests never read the real data/auth.json (the user's 2-step lock); each test starts unlocked."""
    from hindsight import auth
    monkeypatch.setattr(auth, "AUTH_FILE", tmp_path / "auth-isolated.json")
    monkeypatch.setattr(auth, "SESSIONS_FILE", tmp_path / "sessions-isolated.json")
