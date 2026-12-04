"""Characterization of the Seats.aero and SerpAPI parsers (fake samples) and of the escalation wiring.

Run: python -m pytest tests -q"""
import json
from datetime import date

import pytest

from src import escalate, escalation_report
from src.seats_aero import SeatsAeroClient, _parse_search_items
from src.google_flights import SerpApiClient

ON = {"ESCALATION_QUEUE_URL": "https://queue.example.com", "ESCALATION_QUEUE_TOKEN": "tok", "ESCALATION_REPO": "owner/repo"}

ITEM = {
    "id": "av-000", "date": "2030-01-01", "source": "united", "computedLastSeen": "2030-01-01T00:00:00Z",
    "route": {"originAirport": "AAA", "destinationAirport": "BBB"},
    "EAvailable": True, "EMileageCost": "12,500", "ERemainingSeats": 3, "EAirlines": ["XX"], "EDirect": True,
    "BAvailable": False, "BMileageCost": "0",
}


class FakeResp:
    def __init__(self, payload):
        self._p = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._p


@pytest.fixture
def posted(monkeypatch):
    out = []
    monkeypatch.setattr(escalate, "_default_post", lambda url, headers, body, timeout: out.append(json.loads(body)) or 201)
    escalation_report.reset()
    yield out
    escalation_report.reset()


@pytest.fixture
def on(monkeypatch):
    for k, v in ON.items():
        monkeypatch.setenv(k, v)


@pytest.fixture
def off(monkeypatch):
    for k in ON:
        monkeypatch.delenv(k, raising=False)


def seats_client(payload):
    c = SeatsAeroClient(api_key="fake-key")
    c.session.get = lambda *a, **k: FakeResp(payload)
    return c


def test_search_parse_unchanged():
    rows = seats_client({"data": [ITEM]}).search("AAA", "BBB", date(2030, 1, 1), date(2030, 1, 2))
    assert len(rows) == 1
    r = rows[0]
    assert (r.availability_id, r.origin, r.destination, r.source) == ("av-000", "AAA", "BBB", "united")
    assert r.departure_date == date(2030, 1, 1)
    assert r.cabin_cost["economy"] == 12500 and r.cabin_seats["economy"] == 3 and r.cabin_avail["economy"] is True
    assert r.cabin_cost["business"] == 0


def test_off_nothing_posted_and_error_propagates(off, posted):
    bad = dict(ITEM, EMileageCost="n/a")
    with pytest.raises(ValueError):
        _parse_search_items({"data": [bad]}, None)
    assert posted == []


def test_bad_search_item_reports_shape_only(on, posted):
    bad = dict(ITEM, EMileageCost="Sample secret")
    with pytest.raises(ValueError):
        _parse_search_items({"data": [ITEM, bad]}, None)
    assert len(posted) == 1
    b = posted[0]
    assert (b["component"], b["error_class"], b["signal"]) == ("seats-aero", "schema", "search-item-shape")
    assert b["fields"]["error"] == "ValueError"
    text = json.dumps(b)
    assert "secret" not in text and "av-000" not in text and "AAA" not in text
    assert "EMileageCost: string" in b["fixture"]["text"]


def test_trip_parse_unchanged_and_bad_trip_reported(on, posted):
    trip = {"cabin": "economy", "mileageCost": 12500, "totalTaxes": 560, "flightNumbers": "XX1,XX2", "stops": 1}
    t = seats_client(trip).get_trip("av-000")
    assert t.total_taxes == 5.6 and t.flight_numbers == ["XX1", "XX2"]
    with pytest.raises(TypeError):
        seats_client(dict(trip, totalTaxes="Sample $5.60")).get_trip("av-000")
    assert len(posted) == 1 and posted[0]["signal"] == "trip-shape"
    assert "5.60" not in json.dumps(posted[0])


def test_serpapi_bad_flight_reported_and_skipped(on, posted, monkeypatch):
    good = {"flights": [{"airline": "Sample Air", "flight_number": "XX 000", "departure_airport": {"code": "AAA"},
                         "arrival_airport": {"code": "BBB"}}], "price": "1,200", "duration": "2h 5m"}
    bad = {"flights": ["not a segment"], "price": 1}
    monkeypatch.setattr("src.google_flights.requests.get", lambda *a, **k: FakeResp({"flights": {"best_flights": [bad, good]}, "currency": "USD"}))
    res = SerpApiClient(api_key="fake-key").search_flights("AAA", "BBB", date(2030, 1, 1))
    assert len(res.flights) == 1 and res.flights[0].price == 1200 and res.flights[0].duration_minutes == 125
    assert len(posted) == 1
    assert (posted[0]["component"], posted[0]["signal"]) == ("serpapi-flights", "flight-entry-shape")
    assert "not a segment" not in json.dumps(posted[0])
