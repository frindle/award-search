"""Award Travel Finder REST API: British Airways only, off without AWARD_TRAVEL_FINDER_KEY.
Docs (read 2026-12-24): GET /api/v1/{slug}/availability, header X-API-Key, free key = 50 calls a month and economy only.
Runs only when you press the button; cached 24 h so one route and day costs one call."""
import os
import time
from datetime import date
from typing import Optional

import requests

from . import store
from .links import programs

BASE = "https://awardtravelfinder.com/api/v1"
TTL = 86400
CAB = {"economy", "premium", "business", "first"}


def parse_flights(j: dict) -> list:
    out = []
    for f in (j.get("data") or {}).get("flights") or []:
        cab = str(f.get("cabin") or "").lower().replace(" ", "")
        cab = {"premiumeconomy": "premium"}.get(cab, cab)
        pts = f.get("points")
        if cab not in CAB or not isinstance(pts, (int, float)) or pts <= 0 or not f.get("date"):
            continue
        out.append({"date": str(f["date"])[:10], "cabin": cab, "miles": int(pts), "taxes": f.get("taxes"), "currency": str(f.get("taxes_currency") or "")[:3],
                    "seats": f.get("seats") if f.get("seats_reported") else None,
                    "airlines": [str(f.get("operating_carrier") or f.get("airline_code") or "BA")[:3]], "direct": f.get("stops") == 0})
    return out


def search(program: str, o: str, d: str, day: date, cabin: str, now: Optional[float] = None, session=None) -> dict:
    now = now or time.time()
    slug = programs().get(program, {}).get("atf")
    key = os.environ.get("AWARD_TRAVEL_FINDER_KEY", "")
    if not slug:
        return {"ok": False, "reason": "no Award Travel Finder source for this program"}
    if not key:
        return {"ok": False, "reason": "no Award Travel Finder key set (AWARD_TRAVEL_FINDER_KEY)"}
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
    rows = [x for x in parse_flights(j) if x["cabin"] == cabin]
    store.add_obs(program, "flight", o, d, day.isoformat(), cabin, [{k: v for k, v in x.items() if k != "cabin"} for x in rows], "atf", now)
    if not rows and (j.get("usage") or {}).get("cabin_access") == "economy" and cabin != "economy":
        return {"ok": False, "reason": "a free key only returns economy"}
    return {"ok": True, "rows": rows, "left": left}
