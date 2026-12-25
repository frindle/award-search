from datetime import date

from src import calendars, links, pace, store


class R:
    def __init__(self, code, body=None):
        self.status_code, self._b = code, body

    def json(self):
        return self._b


class S:
    def __init__(self, r):
        self.r, self.urls = r, []

    def get(self, url, **k):
        self.urls.append(url)
        return self.r


def on(monkeypatch, pid):
    monkeypatch.setitem(links.programs()[pid], "adapter_on", True)


def test_off_by_default_makes_no_request():
    s = S(R(200, {}))
    r = calendars.fetch("cathay", "HKG", "JFK", date(2027, 3, 10), session=s)
    assert not r["ok"] and "off" in r["reason"] and s.urls == []


def test_cathay_parse_and_store(monkeypatch):
    on(monkeypatch, "cathay")
    s = S(R(200, {"2027-03-10": "H", "2027-03-11": "NA", "2027-03-12": "L"}))
    r = calendars.fetch("cathay", "HKG", "JFK", date(2027, 3, 10), session=s)
    assert r["ok"] and r["rows"][0]["seats"] == 4 and "HKG.JFK.bus.CX" in s.urls[0]
    assert store.get_obs("flight", "HKG", "JFK", "2027-03-10", "business")
    assert [x["date"] for x in calendars.parse_cathay([{"date": "2027-03-12", "status": "L"}])] == ["2027-03-12"]


def test_qantas_parse():
    rows = calendars.parse_qantas({"data": [{"date": "2027-03-10", "points": 70000, "taxes": 120.5, "seats": 2, "airline": "QF", "cabin": "business"}]})
    assert rows[0]["miles"] == 70000 and rows[0]["seats"] == 2


def test_block_stops_program(monkeypatch):
    on(monkeypatch, "cathay")
    s = S(R(429))
    assert "blocked" in calendars.fetch("cathay", "HKG", "JFK", date(2027, 3, 10), session=s, now=1000)["reason"]
    assert not pace.state(links.programs()["cathay"], 1100)["ok"]
    assert len(s.urls) == 1
    assert not calendars.fetch("cathay", "HKG", "JFK", date(2027, 3, 10), session=s, now=1100)["ok"] and len(s.urls) == 1


def test_ana_has_no_reader_yet(monkeypatch):
    on(monkeypatch, "ana")
    assert "sample" in calendars.fetch("ana", "NRT", "JFK", date(2027, 3, 10), session=S(R(200, {})))["reason"]


def test_cathay_has_no_price_and_never_looks_cheapest_or_covered():
    rows = calendars.parse_cathay([{"date": "2027-03-12", "status": "H"}])
    assert rows[0]["miles"] is None
    from src import award_search
    r = award_search._row("cathay", "program", "2027-03-12", None, None, None, 4, ["CX"], True, None, __import__("datetime").date(2027, 3, 12), 1)
    assert r["banks"] == []


def test_qantas_rows_need_their_own_cabin():
    j = {"data": [{"date": "2027-03-10", "points": 90000, "cabin": "Business"}, {"date": "2027-03-10", "points": 50000}]}
    rows = calendars.parse_qantas(j)
    assert [(r["cabin"], r["miles"]) for r in rows] == [("business", 90000)]
