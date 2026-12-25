"""Points estimate from a cash fare (Southwest, JetBlue). Always labelled as an estimate, never stored as a price."""
import time
from datetime import date
from pathlib import Path
from typing import Optional

import yaml

from . import store

CFG = Path(__file__).resolve().parent.parent / "config" / "estimates.yml"
TTL = 86400


def config() -> dict:
    return yaml.safe_load(CFG.read_text())


def points_from_fare(fare: float, cfg: dict) -> int:
    taxes = cfg["fixed_usd"] + cfg["pct"] * fare
    return max(0, round((fare - taxes) / cfg["ratio"]))


def estimate(program: str, o: str, d: str, day: date, client=None, now: Optional[float] = None) -> dict:
    """{ok, estimate: True, rows|reason}. One SerpAPI search per route and day, cached 24 h."""
    cfg = config().get(program)
    now = now or time.time()
    if not cfg:
        return {"ok": False, "estimate": True, "reason": "no estimate for this program"}
    hit = store.get_obs("estimate", o, d, day.isoformat(), "economy", max_age_s=TTL, now=now)
    hit = [h for h in hit if h["program"] == program]
    if hit:
        return {"ok": True, "estimate": True, "rows": hit[0]["rows"], "cached": True}
    try:
        from .google_flights import SerpApiClient
        res = (client or SerpApiClient()).search_flights(o, d, day, "economy")
    except ValueError:
        return {"ok": False, "estimate": True, "reason": "no SerpAPI key set (SERPAPI_API_KEY)"}
    if res.errors:
        return {"ok": False, "estimate": True, "reason": res.errors[0][:120]}
    fares = [f for f in res.flights if cfg["airline"].lower() in f.airline.lower()]
    if not fares:
        return {"ok": False, "estimate": True, "reason": f"no {cfg['airline']} fares in Google Flights for that day"}
    rows = [{"date": day.isoformat(), "miles": points_from_fare(f.price, cfg), "cash": f.price, "currency": f.currency,
             "ratio": cfg["ratio"], "basis": f"(fare - estimated taxes) / {cfg['ratio']}; fare includes taxes",
             "flight": f.flight_number, "airlines": [cfg["airline"]], "direct": f.stops == 0, "seats": None}
            for f in sorted(fares, key=lambda f: f.price)[:3]]
    store.add_obs(program, "estimate", o, d, day.isoformat(), "economy", rows, "serpapi", now=now)
    return {"ok": True, "estimate": True, "rows": rows, "cached": False}
