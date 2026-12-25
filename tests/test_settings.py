import re
from datetime import date

import pytest
from fastapi.testclient import TestClient

from src import atf, settings
from src.webui.app import app

PW = ("x", "right")


@pytest.fixture
def web(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "SETTINGS_FILE", tmp_path / "settings.json")
    for env in settings.ENV_VAR_MAP.values():
        monkeypatch.delenv(env, raising=False)
    monkeypatch.setenv("AWARD_SETTINGS_PASSWORD", "right")
    return TestClient(app, follow_redirects=False)


def save(web, **form):
    token = re.search(r'name="csrf_token" value="([^"]+)"', web.get("/settings", auth=PW).text).group(1)
    return web.post("/settings/save", auth=PW, data={"csrf_token": token, **form})


def test_needs_the_password(web, monkeypatch):
    for auth in (None, ("x", "wrong"), ("right", "")):
        assert web.get("/settings", auth=auth).status_code == 401
        assert web.post("/settings/save", auth=auth, data={"csrf_token": "t"}).status_code == 401
    monkeypatch.delenv("AWARD_SETTINGS_PASSWORD")
    assert web.get("/settings", auth=("x", "")).status_code == 403
    assert web.post("/settings/save", auth=("x", ""), data={"csrf_token": "t"}).status_code == 403
    assert not settings.SETTINGS_FILE.exists()


def test_saves_and_uses_keys_without_showing_them(web):
    r = save(web, seats_aero_api_key=" pro-key\n", award_travel_finder_key="atf-key")
    assert r.headers["location"] == "/settings?saved=1"
    assert settings.get_setting("seats_aero_api_key") == "pro-key"
    assert settings.SETTINGS_FILE.stat().st_mode & 0o777 == 0o600

    class Session:
        def get(self, url, headers, **kw):
            self.key = headers["X-API-Key"]
            raise RuntimeError("stop")
    s = Session()
    with pytest.raises(RuntimeError):
        atf.search("british_airways", "SFO", "LHR", date(2027, 3, 1), "business", session=s)
    assert s.key == "atf-key"

    save(web, serpapi_api_key="serp")  # empty boxes keep what was saved
    assert settings.get_setting("seats_aero_api_key") == "pro-key" and settings.get_setting("serpapi_api_key") == "serp"
    page = web.get("/settings", auth=PW).text
    assert "pro-key" not in page and "atf-key" not in page
