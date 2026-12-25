"""Public award calendars (ANA proven on a real file 2026-12-24; Cathay is terms-banned, parser kept only for tests).
A calendar only runs when adapter_on is set in config."""
import re
import time
from datetime import date, datetime
from typing import List, Optional

import requests

from . import pace, store
from .links import programs

CAB = {"economy": "eco", "premium": "pey", "business": "bus", "first": "fir"}
BLOCK = (403, 429, 503)
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")
CX_SEATS = {"H": 4, "L": 1}  # H many, L few, NA none (research notes)


def _walk(o):
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from _walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v)


def parse_cathay(j) -> List[dict]:
    """Day statuses H / L / NA, from either {date: status} or [{date: .., status/availability: ..}]."""
    out = {}
    for n in _walk(j):
        for k, v in n.items():
            if DATE.match(str(k)) and isinstance(v, str):
                out[str(k)[:10]] = v
        d = next((n[x] for x in ("date", "day", "departureDate") if isinstance(n.get(x), str) and DATE.match(n[x])), None)
        st = next((n[x] for x in ("status", "availability", "availabilityStatus") if isinstance(n.get(x), str)), None)
        if d and st:
            out[d[:10]] = st
    return [{"date": d, "miles": None, "seats": CX_SEATS[s], "airlines": ["CX"], "direct": True, "status": s}
            for d, s in sorted(out.items()) if s in CX_SEATS]


ANA_CLASS = {"economy": "X", "premium": "R", "business": "I", "first": "O"}
ANA_ZONE6 = {"LAX", "SFO", "SEA", "IAD", "JFK", "ORD", "IAH", "YVR", "MEX"}  # shortcut: only North America (Z6) has a real sample; add zones when sampled

ANA_HOME = {"HND", "NRT"}  # the file only lists routes to and from Japan


def parse_ana(text: str, o: str, d: str, day: Optional[date] = None) -> List[dict]:
    """cal([["Departure","Arrival","2026/12/25",...],["NRT","LAX",1,2,3,...]]): per day 3 wide open, 2 open, 1 tight or waitlist, 0 none.
    No miles in the file. Only 2 and 3 count as seats. LookupError: the file says nothing about this route or day."""
    m = re.search(r"cal\((\[.*\])\s*\)", text, re.S)
    if not m:
        raise ValueError("not a calendar file")
    t = __import__("json").loads(m.group(1))
    days = [datetime.strptime(x, "%Y/%m/%d").date().isoformat() for x in t[0][2:]]
    routes = [row for row in t[1:] if row[:2] == [o, d]]
    if not routes:
        raise LookupError("ANA: this route is not in its calendar")
    if day and day.isoformat() not in days:
        raise LookupError(f"ANA: its calendar only covers {days[0]} to {days[-1]}")
    out = []
    for row in routes:
        out += [{"date": dd, "miles": None, "seats": None, "airlines": ["NH"], "direct": True, "status": "wide open" if v == 3 else "open"}
                for dd, v in zip(days, row[2:]) if v in (2, 3)]
    return out


PARSERS = {"cathay": parse_cathay, "ana": parse_ana}  # ANA: needs a real sample first (JS file, format unknown)


def fetch(pid: str, o: str, d: str, day: date, cabin: str = "business", now: Optional[float] = None, session=None) -> dict:
    """One polite request. Returns {ok, rows|reason}. A 403/429/503 is recorded as a block and stops the program."""
    p, now = programs()[pid], now or time.time()
    if not p.get("adapter_on"):
        return {"ok": False, "reason": "off: terms not read yet"}
    if pid not in PARSERS:
        return {"ok": False, "reason": "no reader yet: needs a real sample first"}
    if pid == "ana" and (not ({o.upper(), d.upper()} & ANA_ZONE6 and {o.upper(), d.upper()} & ANA_HOME) or cabin not in ANA_CLASS):
        return {"ok": False, "reason": "ANA: only North America to Japan is read so far"}
    st = pace.state(p, now)
    if not st["ok"]:
        return {"ok": False, "reason": st["reason"], "wait_s": st["wait_s"]}
    url = p["calendar_url"].format(cls=ANA_CLASS.get(cabin, "I"), O=o.upper(), D=d.upper(), cab=CAB.get(cabin, "bus"), ymd=day.strftime("%Y%m%d"), y=day.year, m=f"{day.month:02d}")
    store.add_visit(pid, now)
    try:
        r = (session or requests).get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0 (personal award tool)"})
    except requests.RequestException as e:
        return {"ok": False, "reason": f"network error: {type(e).__name__}"}
    if r.status_code in BLOCK:
        store.add_block(pid, r.status_code, "calendar", now)
        return {"ok": False, "reason": f"blocked (HTTP {r.status_code}); stopped"}
    if r.status_code != 200:
        return {"ok": False, "reason": f"HTTP {r.status_code}"}
    try:
        rows = [x for x in (parse_ana(r.text, o.upper(), d.upper(), day) if pid == "ana" else PARSERS[pid](r.json())) if x["date"] == day.isoformat() and x.get("cabin", cabin) == cabin]
    except LookupError as e:
        return {"ok": False, "reason": str(e)}
    except ValueError:
        return {"ok": False, "reason": "answer was not the expected file"}
    store.add_obs(pid, "flight", o.upper(), d.upper(), day.isoformat(), cabin, rows, "calendar", now)
    return {"ok": True, "rows": rows}


def refresh(o: str, d: str, day: date, cabin: str, now: Optional[float] = None) -> dict:
    """Returns {program: why it could not be read}. An answer under an hour old is used again."""
    why = {}
    for pid, p in programs().items():
        if p["how"] == "calendar" and p.get("adapter_on"):
            if any(x["program"] == pid for x in store.get_obs("flight", o.upper(), d.upper(), day.isoformat(), cabin, 3600, now)):
                continue
            r = fetch(pid, o, d, day, cabin, now)
            if not r["ok"]:
                why[pid] = r["reason"]
    return why
