import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(autouse=True)
def tmp_store(tmp_path, monkeypatch):
    from src import store
    monkeypatch.setattr(store, "DB", tmp_path / "t.db")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Tests never call a real program."""
    import requests

    def refuse(*a, **k):
        raise requests.ConnectionError("network is off in tests")
    monkeypatch.setattr(requests.Session, "send", refuse)
