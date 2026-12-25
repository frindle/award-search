from datetime import date

from fastapi.testclient import TestClient

from src import atf, award_search, store
from src.links import programs
from src.webui.app import app
from tests.test_api_v1 import BODY, H, Seats, run

DAY = date(2027, 3, 10)
CABINS = {"economy": {"available": True, "seats": 5, "points": None, "taxes": None, "taxes_currency": None},
          "premium_economy": {"available": True, "seats": 2, "points": 50000, "taxes": 1, "taxes_currency": "USD"},
          "business": {"available": False, "seats": 0, "points": None}}
SUMMARY = {"success": True, "data": {"flights": [], "availability": {"date": "2027-03-10", "cabins": CABINS}}, "usage": {"remaining_calls": 41}}


class Session:
    def __init__(self, body): self.body, self.urls = body, []
    def get(self, url, **k):
        self.urls.append(url)
        body = self.body
        return type("R", (), {"status_code": 200, "json": lambda self: body})()


def test_cabin_summary_counts_when_the_flight_list_is_empty(monkeypatch):
    monkeypatch.setenv("AWARD_TRAVEL_FINDER_KEY", "k")
    s = Session(SUMMARY)
    r = atf.search("iberia", "JFK", "MAD", DAY, "economy", session=s)
    assert r["ok"] and r["rows"][0]["seats"] == 5 and r["rows"][0]["miles"] is None
    assert s.urls == ["https://awardtravelfinder.com/api/v1/iberia/availability"]
    p = next(x for x in award_search.flight_search("JFK", "MAD", DAY, "economy")["programs"] if x["id"] == "iberia")
    assert p["state"] == "seats" and p["rows"][0]["via"] == "atf" and p["rows"][0]["cover"] is None
    assert [x["cabin"] for x in atf.parse_flights(SUMMARY)] == ["economy", "premium"]


def test_two_rows_without_a_price_do_not_break_the_page(monkeypatch):
    monkeypatch.setenv("AWARD_TRAVEL_FINDER_KEY", "k")
    fl = {"cabin": "Economy", "date": "2027-03-10", "points": None, "airline_code": "TP", "stops": 0}
    atf.search("tap", "JFK", "LIS", DAY, "economy", session=Session({"success": True, "data": {"flights": [fl, fl]}}))
    assert TestClient(app).get("/search?origin=JFK&dest=LIS&day=2027-03-10&cabin=economy").status_code == 200


def test_unknown_or_economy_only_answers_are_not_stored_as_no_seats(monkeypatch):
    monkeypatch.setenv("AWARD_TRAVEL_FINDER_KEY", "k")
    free = {"success": True, "data": {"flights": []}, "usage": {"cabin_access": "economy"}}
    for body in ({"success": True, "data": {"message": "source down"}}, {"success": False}, free):
        assert not atf.search("lifemiles", "JFK", "BOG", DAY, "business", session=Session(body))["ok"]
    assert not store.get_obs("flight", "JFK", "BOG", "2027-03-10", "business")


def test_api_runs_atf_only_when_asked_and_reports_the_reason(monkeypatch):
    monkeypatch.setenv("AWARD_API_TOKEN", "api-secret")
    monkeypatch.delenv("AWARD_TRAVEL_FINDER_KEY", raising=False)
    c = TestClient(app)
    get = lambda jid: {p["id"]: p for p in c.get(f"/api/v1/search/{jid}", headers=H).json()["programs"]}
    assert "atf_reason" not in get(run(monkeypatch, Seats()))["iberia"]
    assert "AWARD_TRAVEL_FINDER_KEY" in get(run(monkeypatch, Seats(), atf=["iberia", "jal"]))["iberia"]["atf_reason"]


def test_every_program_has_a_source_or_a_reader():
    have = ("atf", "seats", "rooms", "cash_rate")
    left = {i for i, p in programs().items() if not any(p.get(k) for k in have) and p["how"] not in ("calendar",)}
    assert left == {"southwest", "jal", "aer_lingus"}  # fare estimate; own browser; own browser


def test_cash_rates_reach_the_page_and_the_api():
    assert programs()["accor"]["cash_rate"]["points"] == 50
    page = TestClient(app).get("/hotels?location=Paris&day=2027-03-10").text
    assert "1,000 points are worth 20 EUR" in page


def test_banned_signin_program_points_to_the_service_not_to_the_extension():
    from src import award_search
    from src.links import programs
    st, why = award_search._not_searched_reason(programs()["tap"], False)
    assert st == "not_searched" and "Award Travel Finder" in why
    assert award_search._not_searched_reason(programs()["jal"], False)[0] == "needs_signin"
