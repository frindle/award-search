"""Award Travel Finder REST API for programs with an `atf` slug, off without AWARD_TRAVEL_FINDER_KEY.
Docs (read 2026-12-24): GET /api/v1/{slug}/availability, header X-API-Key, free key = 50 calls a month and economy only.
Runs only when you press the button; cached 24 h so one route and day costs one call."""
import time
from datetime import date
from typing import Optional

import requests

from . import store
from .links import programs
from .settings import get_setting

BASE = "https://awardtravelfinder.com/api/v1"
TTL = 86400
CAB = {"economy", "premium", "business", "first"}


def _cabin(v) -> str:
    cab = str(v or "").lower().replace(" ", "").replace("_", "")
    return {"premiumeconomy": "premium"}.get(cab, cab)


def _points(v) -> Optional[int]:
    return int(v) if isinstance(v, (int, float)) and v > 0 else None


def parse_flights(j: dict) -> Optional[list]:
    """None = the answer had neither flights nor a cabin summary, so it says nothing about seats. miles None = price not given."""
    data = j.get("data") or {}
    day = data.get("availability") if isinstance(data.get("availability"), dict) else {}
    if not j.get("success") or ("flights" not in data and "cabins" not in day):
        return None
    out = []
    for f in data.get("flights") or []:
        cab = _cabin(f.get("cabin"))
        if cab not in CAB or not f.get("date") or (f.get("seats_reported") and f.get("seats") == 0):
            continue
        out.append({"date": str(f["date"])[:10], "cabin": cab, "miles": _points(f.get("points")), "taxes": f.get("taxes"), "currency": str(f.get("taxes_currency") or "")[:3],
                    "seats": f.get("seats") if f.get("seats_reported") else None,
                    "airlines": [str(c)[:3] for c in [f.get("operating_carrier") or f.get("airline_code")] if c], "direct": f.get("stops") == 0})
    listed = {x["cabin"] for x in out}
    for name, v in (day.get("cabins") or {}).items():  # the flight list can be empty although the day has seats
        if _cabin(name) in CAB - listed and v.get("available") and day.get("date"):
            out.append({"date": str(day["date"])[:10], "cabin": _cabin(name), "miles": _points(v.get("points")), "taxes": v.get("taxes"),
                        "currency": str(v.get("taxes_currency") or "")[:3], "seats": v.get("seats"), "airlines": [], "direct": None})
    return out


def search(program: str, o: str, d: str, day: date, cabin: str, now: Optional[float] = None, session=None) -> dict:
    now = now or time.time()
    slug = programs().get(program, {}).get("atf")
    key = get_setting("award_travel_finder_key")
    if not slug:
        return {"ok": False, "reason": "no Award Travel Finder source for this program"}
    if not key:
        return {"ok": False, "reason": "no Award Travel Finder key set (add it on the Settings page or as AWARD_TRAVEL_FINDER_KEY)"}
    if any(h["program"] == program and h["origin"] == "atf" for h in store.get_obs("flight", o, d, day.isoformat(), cabin, max_age_s=TTL, now=now)):
        return {"ok": True, "cached": True}
    r = (session or requests).get(f"{BASE}/{slug}/availability", headers={"X-API-Key": key}, timeout=60,
                                  params={"departure_code": o, "arrival_code": d, "date": day.isoformat(), "include_flights": "true"})
    if r.status_code in (401, 403, 429):
        return {"ok": False, "reason": f"Award Travel Finder said {r.status_code} (key wrong or monthly allowance used up)"}
    if r.status_code != 200:
        return {"ok": False, "reason": f"Award Travel Finder said {r.status_code}"}
    j = r.json()
    left = (j.get("usage") or {}).get("remaining_calls")
    if left is not None:
        store.meta_set("atf_left", float(left))
    if parse_flights(j) is None:
        return {"ok": False, "reason": "Award Travel Finder's answer was not in the documented form"}
    rows = [x for x in parse_flights(j) if x["cabin"] == cabin]
    if not rows and (j.get("usage") or {}).get("cabin_access") == "economy" and cabin != "economy":
        return {"ok": False, "reason": "a free key only returns economy"}
    store.add_obs(program, "flight", o, d, day.isoformat(), cabin, [{k: v for k, v in x.items() if k != "cabin"} for x in rows], "atf", now)
    return {"ok": True, "rows": rows, "left": left}
