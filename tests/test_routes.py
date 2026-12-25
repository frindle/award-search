import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src import balances, store
from src.webui import award_routes

app = FastAPI()
app.include_router(award_routes.router)
c = TestClient(app)
H = {"Authorization": "Bearer ext-secret"}
ROW = {"date": "2027-03-10", "cabin": "business", "miles": 85000, "seats": 2, "airlines": ["CX"], "direct": True, "o": "HKG", "d": "JFK"}


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("AWARD_EXTENSION_TOKEN", "ext-secret")
    monkeypatch.delenv("AWARD_CODES_URL", raising=False)


@pytest.mark.parametrize("m,u", [("get", "/api/codes"), ("post", "/api/ingest"), ("post", "/api/block"),
                                 ("post", "/api/visit"), ("get", "/api/pace")])
def test_extension_routes_need_the_token(m, u, monkeypatch):
    assert getattr(c, m)(u).status_code == 401
    assert getattr(c, m)(u, headers={"Authorization": "Bearer nope"}).status_code == 401
    monkeypatch.delenv("AWARD_EXTENSION_TOKEN")
    assert getattr(c, m)(u, headers=H).status_code == 503


def test_ingest_validates_and_stores():
    body = {"program": "virgin_atlantic", "kind": "flight", "parser": "virgin_atlantic", "rows": [ROW]}
    assert c.post("/api/ingest", json=body, headers=H).status_code == 200
    assert store.get_obs("flight", "HKG", "JFK", "2027-03-10", "business")
    assert store.proofs()["virgin_atlantic"]
    assert c.post("/api/ingest", json={**body, "program": "nope"}, headers=H).status_code in (400, 422)


def test_ingest_refuses_rows_not_from_that_programs_parser_and_sets_no_proof_without_rows():
    body = {"program": "etihad", "kind": "flight", "rows": [ROW]}
    assert c.post("/api/ingest", json=body, headers=H).status_code == 400  # no parser named
    assert c.post("/api/ingest", json={**body, "parser": "etihad", "rows": []}, headers=H).status_code == 400
    assert c.post("/api/ingest", json={**body, "parser": "etihad", "rows": [{**ROW, "cabin": None}, {**ROW, "miles": 0}]}, headers=H).status_code == 400
    assert "etihad" not in store.proofs()


def test_every_row_is_filed_under_its_own_cabin_and_date():
    rows = [ROW, {**ROW, "cabin": "economy", "miles": 40000}, {**ROW, "date": "2027-03-11"}]
    assert c.post("/api/ingest", json={"program": "virgin_atlantic", "kind": "flight", "parser": "virgin_atlantic", "rows": rows}, headers=H).json()["groups"] == 3
    assert store.get_obs("flight", "HKG", "JFK", "2027-03-10", "economy")[0]["rows"][0]["miles"] == 40000
    assert store.get_obs("flight", "HKG", "JFK", "2027-03-11", "business")
    assert not store.get_obs("flight", "HKG", "JFK", "2027-03-10", "first")


def test_hotel_rows_reach_the_hotel_search():
    from datetime import date
    from src import award_search
    c.get("/go/ihg?city=Tokyo&day=2027-03-10&checkout=2027-03-11", headers={"Sec-Fetch-Site": "same-origin"}, follow_redirects=False)
    r = c.post("/api/ingest", json={"program": "ihg", "kind": "hotel", "parser": "ihg", "rows": [{"hotel": "TYOHA", "night": "2027-03-10", "points": 40000, "room": "King"}]}, headers=H)
    assert r.status_code == 200

    class NoHotels:
        def search(self, *a):
            return []
    res = award_search.hotel_search("Tokyo", date(2027, 3, 10), 1, client=NoHotels())
    ihg = next(p for p in res["programs"] if p["id"] == "ihg")
    assert ihg["state"] == "seats" and ihg["rows"][0]["points"] == 40000


def test_visit_is_not_counted_twice_after_go():
    c.get("/go/virgin_atlantic", headers={"Sec-Fetch-Site": "same-origin"}, follow_redirects=False)
    n = len(store.visits_since("virgin_atlantic", 3600))
    c.post("/api/visit", json={"program": "virgin_atlantic"}, headers=H)
    assert len(store.visits_since("virgin_atlantic", 3600)) == n


def test_codes_disabled_without_mailbox():
    assert c.get("/api/codes", headers=H).json()["enabled"] is False


def test_go_needs_same_origin_and_pace():
    assert c.get("/go/delta", follow_redirects=False).status_code == 404
    r = c.get("/go/delta", headers={"Sec-Fetch-Site": "same-origin"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("https://")
    r = c.get("/go/delta", headers={"Sec-Fetch-Site": "same-origin"}, follow_redirects=False)
    assert r.status_code == 429


def test_balances_unknown_never_zero_and_typed():
    page = c.get("/balances").text
    assert "unknown" in page and ">0<" not in page
    r = c.post("/balances", content="program=delta&amount=45,000", headers={"Sec-Fetch-Site": "same-origin", "content-type": "application/x-www-form-urlencoded"}, follow_redirects=False)
    assert r.status_code == 303 and "45,000" in c.get("/balances").text
    assert c.post("/balances", content="program=delta&amount=1", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert c.post("/balances", content="program=zzz&amount=1", headers={"Sec-Fetch-Site": "same-origin"}).status_code == 400


def test_cover():
    held = {"delta": {"amount": 40000}, "amex": {"amount": 20000}}
    r = balances.cover("delta", 50000, held)
    assert r["short"] == 10000 and r["banks"][0]["need"] == 10000 and r["banks"][0]["covers"] in (True, None)
    assert balances.cover("united", 5000, held)["held"] is None
    assert balances.cover("delta", 30000, held)["short"] == 0


def test_mail_pull_newest_wins(monkeypatch):
    import requests
    monkeypatch.setenv("AWARD_CODES_URL", "https://x.invalid/codes"); monkeypatch.setenv("AWARD_CODES_TOKEN", "t")
    class R:
        def raise_for_status(self): pass
        def json(self): return {"balances": [{"program": "delta", "balance": 5000, "mail_date": "2026-12-01"}]}
    monkeypatch.setattr(requests, "get", lambda *a, **k: R())
    balances.set_typed("delta", 9000)
    balances.pull_mail(force=True)
    assert store.get_balances()["delta"]["amount"] == 9000  # newer typed reading wins


def test_ingest_uses_the_search_the_program_was_opened_from():
    body = {"program": "virgin_atlantic", "kind": "flight", "parser": "virgin_atlantic", "rows": [{**ROW, "o": "", "d": ""}]}
    assert c.post("/api/ingest", json=body, headers=H).status_code == 400
    c.get("/go/virgin_atlantic?o=HKG&d=JFK&day=2027-03-10&cab=business", headers={"Sec-Fetch-Site": "same-origin"}, follow_redirects=False)
    assert c.post("/api/ingest", json=body, headers=H).status_code == 200
    assert store.get_obs("flight", "HKG", "JFK", "2027-03-10", "business")


def test_estimate_button_redirects_back_with_a_reason_when_no_key(monkeypatch):
    monkeypatch.delenv("SERPAPI_API_KEY", raising=False)
    h = {"Sec-Fetch-Site": "same-origin", "content-type": "application/x-www-form-urlencoded"}
    r = c.post("/estimate", content="program=southwest&o=JFK&d=LAX&day=2027-03-10&cab=economy", headers=h, follow_redirects=False)
    assert r.status_code == 303 and "SERPAPI_API_KEY" in r.headers["location"].replace("%28", "(")
    assert c.post("/estimate", content="program=delta&o=JFK&d=LAX&day=2027-03-10", headers=h).status_code == 400
    assert c.post("/estimate", content="program=southwest", headers={"content-type": h["content-type"]}).status_code == 403


def test_balance_from_page_is_stored_but_not_for_banned_programs():
    assert c.post("/api/balance", json={"program": "virgin_atlantic", "amount": 51000}, headers=H).status_code == 200
    assert store.get_balances()["virgin_atlantic"]["amount"] == 51000
    assert c.post("/api/balance", json={"program": "united", "amount": 5}, headers=H).status_code == 400
    assert c.post("/api/balance", json={"program": "virgin_atlantic", "amount": -1}, headers=H).status_code == 400
    assert c.post("/api/balance", json={"program": "virgin_atlantic", "amount": 5}).status_code in (401, 403)


def test_banned_program_rows_are_refused():
    body = {"program": "alaska", "kind": "flight", "parser": "alaska", "rows": [ROW]}
    assert c.post("/api/ingest", json=body, headers=H).status_code == 400
