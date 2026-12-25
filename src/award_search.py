"""One search over all 34 programs. Every program ends in exactly one state, never silently empty.

seats       rows found
none        searched and the answer was no seats
not_searched  nothing was asked (reason says why: no key, reader off, no source)
needs_signin  needs you to sign in first, then one search in the browser
failed      the source errored or was blocked (never shown as no seats)
"""
import time
from datetime import date, timedelta
from typing import List, Optional

from . import balances, calendars, estimate as est, pace, store, transfer_partners as tp
from .links import build_link, programs
from .rooms_aero import RoomsAeroClient
from .seats_aero import CABIN_LETTER, SeatsAeroClient, SeatsAeroError

WYNDHAM_FIXED = " Wyndham prices are fixed by category: 5,000, 15,000, 30,000 or 45,000 points per bedroom per night (since 15 Sep 2026)."
STATES = ("seats", "none", "not_searched", "needs_signin", "failed")
ORDER = {s: i for i, s in enumerate(STATES)}


def _seat_source_map() -> dict:
    return {p["seats"]: pid for pid, p in programs().items() if p.get("seats")}


def _banks(program: str, miles: int, on: date, people: int) -> List[dict]:
    return [{**b, "points": b["points"] * people} for b in tp.best_bank(miles, program, on)]


def _row(program: str, via: str, day, miles: int, taxes, currency, seats, airlines, direct, seen, on: date, people: int) -> dict:
    return {"via": via, "date": str(day), "miles": miles, "taxes": taxes, "currency": currency, "seats": seats,
            "airlines": airlines, "direct": direct, "age_s": int(time.time() - seen) if seen else None,
            "banks": _banks(program, miles, on, people) if miles else [], "enough": (not seats) or seats >= people}


def _attach_cover(progs: list) -> None:
    """Each row gets what you hold, how short you are, and which bank covers it. Unknown stays unknown."""
    held = store.get_balances()
    for p in progs:
        for r in p["rows"]:
            n = r.get("miles") or r.get("points") or 0
            r["cover"] = balances.cover(p["id"], n, held) if n else None  # no price known: never "you hold enough"


def _finish(p: dict, state: str, reason: str, rows: list, link: str, now: float) -> dict:
    rows.sort(key=lambda r: (r["banks"][0]["points"] if r["banks"] else 10**9, r["miles"] or 10**9))
    return {"id": p["id"], "name": p["name"], "kind": p["kind"], "how": p["how"], "state": state, "reason": reason,
            "rows": rows, "link": link, "link_kind": p.get("link_kind"), "terms": p["terms"], "cash_rate": p.get("cash_rate"), "pace": pace.state(p, now)}


def _not_searched_reason(p: dict, have_key: bool) -> tuple:
    if p["how"] == "signin" and p["terms"] != "ban":  # the extension does not read banned programs
        return "needs_signin", "Sign in at the program in your browser, then do one search there."
    if p.get("alt") and not p.get("seats") and not p.get("rooms"):
        return "not_searched", "No allowed source yet. Open the program to check."
    if p.get("seats") or p.get("rooms"):
        return ("not_searched", "The seats.aero key is not set (SEATS_AERO_API_KEY on the server).") if not have_key else ("not_searched", "Not covered by the service for this search.")
    if p.get("terms") == "ban":
        return "not_searched", "The program's terms ban automated reading. " + ("Use Award Travel Finder below, or open it to check." if p.get("atf") else "Open it to check.")
    return "not_searched", "Open the program page; the browser extension records the answer."


def flight_search(origin: str, dest: str, day: date, cabin: str = "business", people: int = 1, flex: int = 0,
                  client=None, now: Optional[float] = None) -> dict:
    now = now or time.time()
    origin, dest = origin.upper(), dest.upper()
    notes: List[str] = []
    svc_rows: dict = {}
    svc_ok, svc_err = False, ""
    try:
        client = client or SeatsAeroClient()
        for a in client.search(origin, dest, day, day + timedelta(days=flex), [cabin]):
            pid = _seat_source_map().get(a.source)
            if pid and a.cabin_avail.get(cabin):
                svc_rows.setdefault(pid, []).append(_row(
                    pid, "service", a.departure_date, a.cabin_cost[cabin], None, None, a.cabin_seats[cabin] or None,
                    a.cabin_airlines[cabin], a.cabin_direct[cabin], None, day, people))
        svc_ok = True
    except ValueError:
        svc_err = "no key"
    except SeatsAeroError as e:
        svc_err = str(e)
        notes.append(svc_err)
    unread = calendars.refresh(origin, dest, day, cabin, now)  # nothing runs unless a calendar adapter is switched on
    obs = {}
    for i in range(flex + 1):  # what the extension filed for each day of the window
        for o in store.get_obs("flight", origin, dest, (day + timedelta(days=i)).isoformat(), cabin, now=now):
            if o["program"] in obs:
                obs[o["program"]] = dict(obs[o["program"]], rows=obs[o["program"]]["rows"] + o["rows"], seen=max(o["seen"], obs[o["program"]]["seen"]))
            else:
                obs[o["program"]] = o
    out = []
    for pid, p in programs().items():
        if p["kind"] == "hotel":
            continue
        link = build_link(pid, origin, dest, day)
        rows = list(svc_rows.get(pid, []))
        o = obs.get(pid)
        if o:
            rows += [_row(pid, "atf" if o["origin"] == "atf" else "program", r["date"], r["miles"], r.get("taxes"), r.get("currency"), r.get("seats"),
                          r.get("airlines", []), r.get("direct"), o["seen"], day, people) for r in o["rows"]]
        if rows:
            out.append(_finish(p, "seats", "", rows, link, now))
        elif o:
            out.append(_finish(p, "none", "Searched at the program, no seats.", [], link, now))
        elif p.get("seats") and svc_ok:
            out.append(_finish(p, "none", "seats.aero has no seats cached for this day.", [], link, now))
        elif p.get("seats") and svc_err and svc_err != "no key":
            out.append(_finish(p, "failed", svc_err, [], link, now))
        else:
            st, why = _not_searched_reason(p, svc_err != "no key")
            out.append(_finish(p, st, f"{why} (Not read: {unread[pid]}.)" if pid in unread else why, [], link, now))
    out.sort(key=lambda r: (ORDER[r["state"]], r["rows"][0]["banks"][0]["points"] if r["rows"] and r["rows"][0]["banks"] else 10**9))
    est_cfg = est.config()
    for p in out:
        if p["id"] in est_cfg:  # cached cash-fare estimates only; a SerpAPI search runs only when the button is pressed
            hit = [h for h in store.get_obs("estimate", origin, dest, day.isoformat(), "economy", max_age_s=est.TTL, now=now) if h["program"] == p["id"]]
            p["estimates"] = hit[0]["rows"] if hit else []
            p["can_estimate"] = True
    for p in out:
        if programs()[p["id"]].get("atf"):
            p["can_atf"] = True
            p["atf_left"] = int(store.meta_get("atf_left")) if store.meta_get("atf_left") else None
    _attach_cover(out)
    return {"programs": out, "notes": notes, "query": dict(origin=origin, dest=dest, day=day.isoformat(), cabin=cabin, people=people)}


def hotel_search(location: str, checkin: date, nights: int = 1, people: int = 1, client=None, now: Optional[float] = None) -> dict:
    now = now or time.time()
    hotels, err = [], ""
    try:
        client = client or RoomsAeroClient()
        hotels = client.search(location, checkin, checkin, nights)
    except ValueError:
        err = "no key"
    except SeatsAeroError as e:
        err = str(e)
    loc = location.strip().lower()
    for night in range(nights):  # what the extension filed from program pages; matched on city or hotel name
        for o in store.get_obs_day("hotel", (checkin + timedelta(days=night)).isoformat(), now=now):
            for r in o["rows"]:
                if loc and (loc in r["city"].lower() or loc in r["hotel"].lower()):
                    hotels.append({"program": o["program"], "name": r["hotel"], "city": r["city"], "country": "", "category": None,
                                   "points": r["points"], "suite_points": 0, "cash_minor": 0, "currency": "", "date": r["night"],
                                   "nights": 1, "cpp": None, "checked": "", "room": r["room"], "via": "program"})
    by = {}
    for h in hotels:
        h = dict(h)
        h["banks"] = _banks(h["program"], h["points"], checkin, 1) if h["points"] else []
        by.setdefault(h["program"], []).append(h)
    out = []
    for pid, p in programs().items():
        if p["kind"] != "hotel":
            continue
        link = build_link(pid, city=location, day=checkin, checkout=checkin + timedelta(days=nights))
        rows = sorted([h for h in by.get(pid, []) if h["points"]], key=lambda h: h["points"])
        if rows:
            r = _finish(p, "seats", "", [], link, now); r["rows"] = rows
        elif p.get("rooms") and not err:
            r = _finish(p, "none", "Rooms.aero has no award rooms for these dates." + (WYNDHAM_FIXED if pid == "wyndham" else ""), [], link, now)
        elif p.get("rooms") and err != "no key":
            r = _finish(p, "failed", err, [], link, now)
        else:
            st, why = _not_searched_reason(p, err != "no key")
            r = _finish(p, st, why, [], link, now)
        out.append(r)
    out.sort(key=lambda r: (ORDER[r["state"]], r["rows"][0]["points"] if r["rows"] else 0))
    _attach_cover(out)
    return {"programs": out, "notes": [err] if err and err != "no key" else [],
            "query": dict(location=location, day=checkin.isoformat(), nights=nights, people=people)}
