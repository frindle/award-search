"""Public award calendars (Cathay, ANA, Qantas). Off until the owner reads the program's terms and sets adapter_on.
Parsers are written from the research notes, not from a captured answer: they stay 'not proven yet' until a real capture passes."""
import re
import time
from datetime import date, datetime
from typing import List, Optional

import requests

from . import pace, store
from .links import programs

QF_CABIN = {"economy": "economy", "premium economy": "premium", "premium": "premium", "business": "business", "first": "first"}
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


def parse_qantas(j) -> List[dict]:
    rows = []
    for n in _walk(j):
        d = next((n[x] for x in ("date", "departureDate", "day") if isinstance(n.get(x), str) and DATE.match(n[x])), None)
        pts = next((n[x] for x in ("points", "pointsRequired", "miles") if isinstance(n.get(x), (int, float)) and n[x] > 0), None)
        if d and pts:
            tax = next((n[x] for x in ("taxes", "taxesAndCharges", "cash") if isinstance(n.get(x), (int, float))), None)
            seats = next((n[x] for x in ("seats", "seatsAvailable", "seatsLeft") if isinstance(n.get(x), int)), None)
            cab = QF_CABIN.get(str(n.get("cabin") or n.get("cabinClass") or "").lower())
            if not cab:
                continue  # a row without its own cabin is dropped, never filed under the searched one
            al = n.get("airline") or n.get("carrier") or "QF"
            rows.append({"date": d[:10], "cabin": cab, "miles": int(pts), "taxes": tax, "seats": seats, "airlines": [str(al)[:3]], "direct": n.get("stops", 0) == 0})
    return rows


PARSERS = {"cathay": parse_cathay, "qantas": parse_qantas}  # ANA: needs a real sample first (JS file, format unknown)


def fetch(pid: str, o: str, d: str, day: date, cabin: str = "business", now: Optional[float] = None, session=None) -> dict:
    """One polite request. Returns {ok, rows|reason}. A 403/429/503 is recorded as a block and stops the program."""
    p, now = programs()[pid], now or time.time()
    if not p.get("adapter_on"):
        return {"ok": False, "reason": "off: terms not read yet"}
    if pid not in PARSERS:
        return {"ok": False, "reason": "no reader yet: needs a real sample first"}
    st = pace.state(p, now)
    if not st["ok"]:
        return {"ok": False, "reason": st["reason"], "wait_s": st["wait_s"]}
    url = p["calendar_url"].format(O=o.upper(), D=d.upper(), cab=CAB.get(cabin, "bus"), ymd=day.strftime("%Y%m%d"), y=day.year, m=f"{day.month:02d}")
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
        rows = [x for x in PARSERS[pid](r.json()) if x["date"] == day.isoformat() and x.get("cabin", cabin) == cabin]
    except ValueError:
        return {"ok": False, "reason": "answer was not JSON"}
    store.add_obs(pid, "flight", o.upper(), d.upper(), day.isoformat(), cabin, rows, "calendar", now)
    return {"ok": True, "rows": rows}


def refresh(o: str, d: str, day: date, cabin: str, now: Optional[float] = None) -> None:
    for pid, p in programs().items():
        if p["how"] == "calendar" and p.get("adapter_on"):
            fetch(pid, o, d, day, cabin, now)
