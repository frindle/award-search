from datetime import date

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src import award_search, estimate, store
from src.seats_aero import SeatsAeroError, parse_availability
from src.webui import api_v1, award_routes
from tests.test_core import AVAIL

app = FastAPI()
app.include_router(api_v1.router)
app.include_router(award_routes.router)
c = TestClient(app)
H = {"Authorization": "Bearer api-secret"}
BODY = {"from": "JFK", "to": "LHR", "date": "2027-03-10", "cabin": "business"}


class Seats:
    def __init__(self, err=None):
        self.err, self.n = err, 0

    def search(self, *a, **k):
        self.n += 1
        if self.err:
            raise self.err
        return [parse_availability(AVAIL)]


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("AWARD_API_TOKEN", "api-secret")
    monkeypatch.setenv("AWARD_EXTENSION_TOKEN", "ext-secret")
    monkeypatch.setenv("AWARD_CODES_URL", "")


def test_auth():
    assert c.get("/api/v1/programs").status_code == 401
    assert c.get("/api/v1/programs", headers={"Authorization": "Bearer x"}).status_code == 401


def test_token_unset_is_404(monkeypatch):
    monkeypatch.delenv("AWARD_API_TOKEN")
    assert c.get("/api/v1/programs", headers=H).status_code == 404
    assert c.post("/api/v1/search", json=BODY, headers=H).status_code == 404


def test_programs_and_balances():
    assert len(c.get("/api/v1/programs", headers=H).json()) == 34
    b = c.get("/api/v1/balances", headers=H).json()
    assert len(b) == 37 and all(r["amount"] is None and not r["known"] for r in b)


def run(monkeypatch, seats, **extra):
    monkeypatch.setattr(api_v1, "seats_client", lambda: seats)
    r = c.post("/api/v1/search", json={**BODY, **extra}, headers=H)
    assert r.status_code == 200
    return r.json()["id"]


def test_search_start_to_finish_and_needs_browser_becomes_done(monkeypatch):
    jid = run(monkeypatch, Seats())
    j = c.get(f"/api/v1/search/{jid}", headers=H).json()
    st = {p["id"]: p for p in j["programs"]}
    assert len(st) == 25
    assert st["virgin_atlantic"]["status"] == "done" and st["virgin_atlantic"]["results"][0]["points"] == 47500
    assert st["virgin_atlantic"]["results"][0]["estimate"] is False
    assert st["amtrak"]["status"] == "needs_browser" and st["cathay"]["link"].startswith("https://")
    assert st["southwest"]["status"] == "link_only"
    store.add_obs("amtrak", "flight", "JFK", "LHR", "2027-03-10", "business", [{"date": "2027-03-10", "miles": 70000, "seats": 1, "airlines": ["CX"], "direct": False}], "extension")
    j = c.get(f"/api/v1/search/{jid}", headers=H).json()
    cx = next(p for p in j["programs"] if p["id"] == "amtrak")
    assert cx["status"] == "done" and cx["results"][0]["points"] == 70000


def test_cached_search_reuses_job_and_one_seats_call(monkeypatch):
    s = Seats()
    a = run(monkeypatch, s)
    b = run(monkeypatch, s)
    assert a == b and s.n == 1


def test_service_error_is_error_and_no_key_is_link_only(monkeypatch):
    j = c.get(f"/api/v1/search/{run(monkeypatch, Seats(SeatsAeroError('rate limit (429)', 429)))}", headers=H).json()
    assert {p["id"]: p["status"] for p in j["programs"]}["united"] == "error"
    j = c.get(f"/api/v1/search/{run(monkeypatch, Seats(ValueError('no key')), cabin='first')}", headers=H).json()
    assert {p["id"]: p["status"] for p in j["programs"]}["united"] == "link_only"


def test_bad_input():
    assert c.post("/api/v1/search", json={"from": "JFK"}, headers=H).status_code == 400
    assert c.post("/api/v1/search", json={**BODY, "programs": ["nope"]}, headers=H).status_code == 400


def test_estimate_is_labelled_and_never_replaces_price(monkeypatch):
    from src.google_flights import FlightOption, PositionSearchResult

    class Serp:
        def search_flights(self, o, d, day, cabin):
            f = FlightOption("Southwest", "WN100", o, d, "", "", 300, 0, 200.0, "USD", cabin)
            return PositionSearchResult(o, d, day, cabin, [f])
    monkeypatch.setattr(api_v1, "serp_client", lambda: Serp())
    jid = run(monkeypatch, Seats(), estimate=["southwest"])
    sw = next(p for p in c.get(f"/api/v1/search/{jid}", headers=H).json()["programs"] if p["id"] == "southwest")
    e = sw["estimates"][0]
    assert e["estimate"] is True and e["source"] == "cash fare estimate" and sw["results"] == []
    assert 12000 < e["miles"] < 15000


def test_estimate_without_key(monkeypatch):
    class NoKey:
        def search_flights(self, *a):
            raise ValueError("no key")
    r = estimate.estimate("jetblue", "JFK", "BOS", date(2027, 3, 10), client=NoKey())
    assert not r["ok"] and "SERPAPI" in r["reason"]


def test_no_secrets_in_v1_answers(monkeypatch):
    monkeypatch.setenv("AWARD_CODES_URL", "https://x.invalid/codes")
    jid = run(monkeypatch, Seats())
    body = " ".join(c.get(u, headers=H).text for u in ("/api/v1/programs", "/api/v1/balances", f"/api/v1/search/{jid}"))
    for bad in ("api-secret", "ext-secret", "x.invalid", "confirmation", '"code"'):
        assert bad not in body


@pytest.mark.parametrize("body", [{**BODY, "from": "BOS", "to": "LAX", "estimate": ["jetblue"]}, {"place": "Tokyo", "check_in": "2027-03-10"}])
def test_missing_key_is_never_reported_as_no_seats(monkeypatch, body):
    monkeypatch.delenv("SEATS_AERO_API_KEY", raising=False)
    monkeypatch.delenv("SERPAPI_API_KEY", raising=False)
    monkeypatch.setattr("src.settings.load_settings", lambda: {})
    jid = c.post("/api/v1/search", json=body, headers=H).json()["id"]
    j = c.get(f"/api/v1/search/{jid}", headers=H).json()
    assert not [p["id"] for p in j["programs"] if p["status"] == "done"]
    assert any("SEATS_AERO_API_KEY" in p["reason"] for p in j["programs"])
    if "estimate" in body:
        assert "SERPAPI_API_KEY" in str(j)
