from datetime import date

import pytest

from src import award_search, links, pace, store, transfer_partners as tp
from src.rooms_aero import parse_hotel
from src.seats_aero import SeatsAeroClient, SeatsAeroError, parse_availability, parse_trip

AVAIL = {"ID": "a1", "Route": {"OriginAirport": "JFK", "DestinationAirport": "LHR", "Source": "virginatlantic"},
         "Date": "2027-03-10", "Source": "virginatlantic", "YAvailable": False, "JAvailable": True, "JMileageCost": "47500",
         "JRemainingSeats": 2, "JAirlines": "VS, DL", "JDirect": True, "UpdatedAt": "2026-12-20T00:00:00Z"}


class Resp:
    def __init__(self, status, body):
        self.status_code, self._b = status, body

    def json(self):
        if self._b is None:
            raise ValueError
        return self._b


class FakeSession:
    def __init__(self, resps):
        self.resps, self.calls, self.headers = list(resps), [], {}

    def get(self, url, params=None, timeout=0):
        self.calls.append((url, dict(params or {})))
        return self.resps.pop(0)


def client(*resps):
    c = SeatsAeroClient(api_key="k")
    c.session = FakeSession(resps)
    return c


def test_parse_availability_uses_current_field_names():
    a = parse_availability(AVAIL)
    assert (a.origin, a.destination, a.source) == ("JFK", "LHR", "virginatlantic")
    assert a.cabin_avail["business"] and not a.cabin_avail["economy"]
    assert a.cabin_cost["business"] == 47500 and a.cabin_seats["business"] == 2
    assert a.cabin_airlines["business"] == ["VS", "DL"]


def test_parse_trip_taxes_in_major_units():
    t = parse_trip({"Cabin": "business", "MileageCost": 47500, "TotalTaxes": 560, "TaxesCurrency": "USD", "Carriers": "VS", "AvailabilityID": "a1"})
    assert t.total_taxes == 5.6 and t.carriers == ["VS"]


def test_search_pages_and_sends_cabins():
    c = client(Resp(200, {"data": [AVAIL], "hasMore": True, "cursor": 7}), Resp(200, {"data": [AVAIL], "hasMore": False}))
    out = c.search("jfk", "lhr", date(2027, 3, 10), date(2027, 3, 10), ["business"], ["virginatlantic"])
    assert len(out) == 2
    assert c.session.calls[1][1]["cursor"] == 7 and c.session.calls[0][1]["origin_airport"] == "JFK"
    assert c.session.calls[0][1]["cabins"] == "business" and c.session.calls[0][1]["sources"] == "virginatlantic"


@pytest.mark.parametrize("status", [401, 429, 500])
def test_errors_are_errors_not_empty(status):
    with pytest.raises(SeatsAeroError) as e:
        client(Resp(status, {})).search("JFK", "LHR")
    assert e.value.status == status


def test_not_json_is_error():
    with pytest.raises(SeatsAeroError):
        client(Resp(200, None)).search("JFK", "LHR")


def test_transfer_config_covers_all_34_and_matches_programs():
    assert set(tp.load()["programs"]) == set(links.programs()) and len(links.programs()) == 34


def test_ratios():
    assert tp.points_needed(50000, "amex", "cathay") == 62500
    assert tp.points_needed(10000, "amex", "hilton") == 5000
    assert tp.points_needed(1000, "chase", "delta") is None
    assert tp.points_needed(30000, "bilt", "hyatt", date(2026, 12, 31)) == 30000
    assert tp.points_needed(30000, "bilt", "hyatt", date(2027, 1, 1)) == 40000
    iberia = tp.best_bank(10000, "iberia")
    assert any(b["conflict"] for b in iberia)
    assert tp.ratio_drift([{"program": "delta", "bank": "amex", "ratio": [1, 2]}])


def test_every_program_has_a_link_and_terms():
    for pid, p in links.programs().items():
        assert links.build_link(pid, "JFK", "LHR", date(2027, 3, 10), "Paris").startswith("https://")
        assert p["terms"] in ("ban", "ok", "unchecked", "own_risk", "commercial_only", "unread")


def test_pace_blocks_and_gaps():
    p = links.programs()["delta"]
    assert pace.state(p, now=1000)["ok"]
    store.add_visit("delta", now=1000)
    assert not pace.state(p, now=1005)["ok"] and pace.state(p, now=1011)["ok"]
    store.add_block("delta", 429, "x", now=2000)
    s = pace.state(p, now=2100)
    assert not s["ok"] and s["wait_s"] > 0
    assert pace.state(p, now=2000 + 901)["ok"]
    store.add_block("delta", 403, "x", now=3000)
    assert not pace.state(p, now=3000 + 901)["ok"]  # second block: stopped for the day


def test_pace_day_limit():
    p = links.programs()["delta"]
    for i in range(60):
        store.add_visit("delta", now=1000 + i * 100)
    assert "daily" in pace.state(p, now=1000 + 60 * 100 + 50)["reason"] or "hourly" in pace.state(p, now=1000 + 60 * 100 + 50)["reason"]


class FakeSeats:
    def __init__(self, items=None, err=None):
        self.items, self.err = items or [], err

    def search(self, *a, **k):
        if self.err:
            raise self.err
        return [parse_availability(i) for i in self.items]


def states(res):
    return {p["id"]: p["state"] for p in res["programs"]}


def test_all_34_present_and_states_distinct():
    res = award_search.flight_search("JFK", "LHR", date(2027, 3, 10), "business", client=FakeSeats([AVAIL]))
    st = states(res)
    assert len(res["programs"]) == 25 and "hyatt" not in st  # 34 minus 9 hotels
    assert st["virgin_atlantic"] == "seats"
    assert st["united"] == "none"        # service answered, nothing cached
    assert st["flying_blue"] == "none"
    assert st["southwest"] == "not_searched"
    assert st["jal"] == "needs_signin"
    row = res["programs"][0]["rows"][0]
    assert row["banks"][0]["points"] == 47500 and row["via"] == "service"


def test_service_error_is_failed_never_none():
    res = award_search.flight_search("JFK", "LHR", date(2027, 3, 10), "business", client=FakeSeats(err=SeatsAeroError("rate limit (429)", 429)))
    st = states(res)
    assert st["united"] == "failed" and st["virgin_atlantic"] == "failed" and res["notes"]
    assert "none" not in st.values() or st["southwest"] != "none"


def test_no_key_means_not_searched():
    class NoKey:
        def search(self, *a, **k):
            raise ValueError("no key")
    st = states(award_search.flight_search("JFK", "LHR", date(2027, 3, 10), "business", client=NoKey()))
    assert st["united"] == "not_searched"


def test_program_observation_is_used_and_labelled():
    store.add_obs("cathay", "flight", "HKG", "JFK", "2027-03-10", "business",
                  [{"date": "2027-03-10", "miles": 85000, "seats": 2, "airlines": ["CX"], "direct": True}], "extension")
    res = award_search.flight_search("HKG", "JFK", date(2027, 3, 10), "business", client=FakeSeats())
    c = next(p for p in res["programs"] if p["id"] == "cathay")
    assert c["state"] == "seats" and c["rows"][0]["via"] == "program"
    assert c["rows"][0]["banks"][0]["bank"] in ("chase", "bilt")


def test_hotel_search_states():
    class FakeRooms:
        def search(self, *a, **k):
            return [parse_hotel({"hotel": {"source": "hyatt", "name": "Hotel X", "city": "Paris"}, "lowest_award_standard": 25000, "standard_nights": 1})]
    res = award_search.hotel_search("Paris", date(2027, 3, 10), 1, client=FakeRooms())
    st = states(res)
    assert len(st) == 9
    assert st["hyatt"] == "seats" and st["hilton"] == "none" and st["accor"] == "not_searched" and st["lhw"] == "not_searched"
