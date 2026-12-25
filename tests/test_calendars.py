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


def test_block_stops_program(monkeypatch):
    on(monkeypatch, "cathay")
    s = S(R(429))
    assert "blocked" in calendars.fetch("cathay", "HKG", "JFK", date(2027, 3, 10), session=s, now=1000)["reason"]
    assert not pace.state(links.programs()["cathay"], 1100)["ok"]
    assert len(s.urls) == 1
    assert not calendars.fetch("cathay", "HKG", "JFK", date(2027, 3, 10), session=s, now=1100)["ok"] and len(s.urls) == 1


def test_ana_fetch_reads_the_file_and_refuses_other_zones(monkeypatch):
    import pathlib
    on(monkeypatch, "ana")
    r = R(200); r.text = (pathlib.Path(__file__).parent / "fixtures" / "ana_cal_Z6_I_N.js").read_text()
    out = calendars.fetch("ana", "NRT", "SFO", date(2026, 12, 27), session=S(r))
    assert out["ok"] and out["rows"][0]["date"] == "2026-12-27"
    for o, d in (("NRT", "LHR"), ("JFK", "LHR"), ("SFO", "LAX")):
        assert "North America" in calendars.fetch("ana", o, d, date(2027, 3, 10), session=S(R(200)))["reason"]


def test_ana_never_says_no_seats_for_what_its_file_does_not_cover(monkeypatch):
    import pathlib
    on(monkeypatch, "ana")
    r = R(200); r.text = (pathlib.Path(__file__).parent / "fixtures" / "ana_cal_Z6_I_N.js").read_text()
    assert "only covers" in calendars.fetch("ana", "NRT", "SFO", date(2027, 9, 1), session=S(r), now=1000)["reason"]
    assert "not in its calendar" in calendars.fetch("ana", "NRT", "JFK", date(2027, 1, 10), session=S(r), now=2000)["reason"]
    assert calendars.store.get_obs("flight", "NRT", "JFK", "2027-01-10", "business", now=2000) == []


def test_cathay_has_no_price_and_never_looks_cheapest_or_covered():
    rows = calendars.parse_cathay([{"date": "2027-03-12", "status": "H"}])
    assert rows[0]["miles"] is None
    from src import award_search
    r = award_search._row("cathay", "program", "2027-03-12", None, None, None, 4, ["CX"], True, None, __import__("datetime").date(2027, 3, 12), 1)
    assert r["banks"] == []


def test_ana_calendar_from_a_real_file():
    """tests/fixtures/ana_cal_Z6_I_N.js is a trimmed copy of the public file recorded 2026-12-24 (business, North America, general member)."""
    import pathlib
    t = (pathlib.Path(__file__).parent / "fixtures" / "ana_cal_Z6_I_N.js").read_text()
    rows = calendars.parse_ana(t, "NRT", "SFO")
    assert rows and all(r["miles"] is None and r["status"] in ("open", "wide open") for r in rows)
    assert rows[0]["date"] == "2026-12-27"
    assert calendars.parse_ana(t, "LAX", "HND")[0]["date"] == "2026-12-25"
    with __import__("pytest").raises(LookupError):
        calendars.parse_ana(t, "NRT", "XXX")
    with __import__("pytest").raises(ValueError):
        calendars.parse_ana("<html>heavy traffic</html>", "NRT", "SFO")
