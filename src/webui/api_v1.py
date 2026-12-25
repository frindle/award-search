"""Read-only JSON API for Claude Code. Same search functions as the pages. Off (404) unless AWARD_API_TOKEN is set.
Never returns sign-in codes, confirmation links, tokens or member numbers."""
import dataclasses
import hmac
import os
import secrets
import time
from datetime import date, datetime, timedelta
from typing import Optional

import requests
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import atf, award_search, balances, estimate as est, pace, store
from ..links import build_link, programs
from ..rooms_aero import RoomsAeroClient
from ..seats_aero import SeatsAeroAvailability, SeatsAeroClient, SeatsAeroError

router = APIRouter(prefix="/api/v1")
CABINS = ("economy", "premium", "business", "first")
CACHE_S = 600


def seats_client():
    return SeatsAeroClient()


def rooms_client():
    return RoomsAeroClient()


def serp_client():
    return None  # est.estimate builds the SerpApiClient itself


def _auth(request: Request) -> None:
    want = os.environ.get("AWARD_API_TOKEN", "")
    if not want:
        raise HTTPException(404)
    got = request.headers.get("authorization", "").removeprefix("Bearer ")
    if not hmac.compare_digest(got.encode(), want.encode()):
        raise HTTPException(401, "bad token")


class _Rec:
    """Wraps the seats.aero client and keeps the raw rows so GET can rebuild the answer without a new call."""
    def __init__(self, make):  # make builds the client; called in search() so a missing key is recorded too
        self.make, self.items, self.err = make, [], None

    def search(self, *a, **k):
        try:
            out = self.make().search(*a, **k)
        except (ValueError, SeatsAeroError) as e:
            self.err = {"type": "key"} if type(e) is ValueError else {"type": "api", "msg": str(e), "status": e.status}
            raise
        self.items = [dict(dataclasses.asdict(x), departure_date=str(x.departure_date) if x.departure_date else None) for x in out]
        return out


def _raise(err):
    if err:
        raise ValueError("no key") if err["type"] == "key" else SeatsAeroError(err["msg"], err.get("status", 0))


class _Replay:
    def __init__(self, items, err=None):
        self.items, self.err = items, err

    def search(self, *a, **k):
        _raise(self.err)
        out = []
        for i in self.items:
            i = dict(i)
            i["departure_date"] = date.fromisoformat(i["departure_date"]) if i["departure_date"] else None
            out.append(SeatsAeroAvailability(**i))
        return out


class _ReplayRooms:
    def __init__(self, items, err=None):
        self.items, self.err = items, err

    def search(self, *a, **k):
        _raise(self.err)
        return self.items


class _RecRooms:
    def __init__(self, make):  # make builds the client; called in search() so a missing key is recorded too
        self.make, self.items, self.err = make, [], None

    def search(self, *a, **k):
        try:
            self.items = self.make().search(*a, **k)
        except (ValueError, SeatsAeroError) as e:
            self.err = {"type": "key"} if type(e) is ValueError else {"type": "api", "msg": str(e), "status": e.status}
            raise
        return self.items


def _status(p: dict) -> dict:
    """One program's api status: done | running | needs_browser | link_only | error."""
    st, reason = p["state"], p.get("reason", "")
    if st in ("seats", "none"):
        s = "done"
    elif st == "failed":
        s = "error"
    elif st == "needs_signin" or (p["how"] in ("reader", "signin") and st == "not_searched"):
        s = "needs_browser"
    else:
        s = "link_only"
    out = {"id": p["id"], "name": p["name"], "status": s, "reason": reason, "link": p["link"], "terms": p["terms"],
           "results": [_row(p, r) for r in p["rows"]]}
    if p.get("cash_rate"):
        out["cash_rate"] = p["cash_rate"]  # points = cash price * points; an estimate unless exact
    if s == "needs_browser" and not p["pace"]["ok"]:
        out["retry_in_s"] = p["pace"]["wait_s"]
        out["reason"] = (reason + " " if reason else "") + f"Opening paused: {p['pace']['reason']}."
    return out


def _row(p: dict, r: dict) -> dict:
    base = {"source": r.get("via"), "read_s_ago": r.get("age_s"), "link": p["link"], "estimate": False, "cover": r.get("cover")}
    if p["kind"] == "hotel":
        return {**base, "points": r["points"], "taxes": None, "room": r["name"], "city": r["city"], "nights": r["nights"],
                "cash_minor": r["cash_minor"], "currency": r["currency"], "banks": r["banks"]}
    return {**base, "points": r["miles"], "taxes": r.get("taxes"), "currency": r.get("currency"), "date": r["date"],
            "seats": r.get("seats"), "flight": ",".join(r.get("airlines") or []), "direct": r.get("direct"), "banks": r["banks"]}


def _build(job: dict) -> dict:
    par, raw = job["params"], job["raw"]
    if job["kind"] == "flights":
        res = award_search.flight_search(par["from"], par["to"], date.fromisoformat(par["date"]), par["cabin"], par["passengers"],
                                         par["flex"], client=_Replay(raw["seats"], raw.get("err")))
    else:
        res = award_search.hotel_search(par["place"], date.fromisoformat(par["check_in"]), par["nights"], par["passengers"],
                                        client=_ReplayRooms(raw["rooms"], raw.get("err")))
    want = par.get("programs")
    progs = [_status(p) for p in res["programs"] if not want or p["id"] in want]
    for e in raw.get("estimates", {}).values():
        for q in progs:
            if q["id"] == e["program"] and e.get("ok"):
                q["estimates"] = [{**r, "estimate": True, "source": "cash fare estimate", "link": q["link"]} for r in e["rows"]]
            elif q["id"] == e["program"]:
                q["estimate_reason"] = e["reason"]
    for q in progs:
        if q["id"] in raw.get("atf", {}):
            q["atf_reason"] = raw["atf"][q["id"]]
    return {"programs": progs, "notes": res["notes"], "query": par}


@router.get("/programs")
def list_programs(request: Request):
    _auth(request)
    proofs = store.proofs()
    out = []
    for pid, p in programs().items():
        pr = proofs.get(pid)
        out.append({"id": pid, "name": p["name"], "kind": p["kind"], "method": p["how"], "terms": p["terms"], "atf": bool(p.get("atf")),
                    "last_success": pr["ts"] if pr else None, "pace": pace.state(p)})
    return out


@router.get("/balances")
def get_balances(request: Request):
    _auth(request)
    return [{k: r[k] for k in ("id", "name", "amount", "source", "age_s")} | {"known": r["amount"] is not None} for r in balances.listing()]


@router.post("/search")
async def start(request: Request):
    _auth(request)
    b = await request.json()
    try:
        if b.get("place") or b.get("property"):
            ci = date.fromisoformat(b["check_in"])
            co = date.fromisoformat(b.get("check_out") or (ci + timedelta(days=1)).isoformat())
            par = {"place": str(b.get("place") or b["property"])[:80], "check_in": ci.isoformat(), "nights": max(1, min(5, (co - ci).days)),
                   "passengers": 1, "programs": b.get("programs")}
            kind = "hotels"
        else:
            day = date.fromisoformat(str(b["date"]))
            end = date.fromisoformat(str(b.get("date_end") or b["date"]))
            cabin = b.get("cabin", "business")
            if cabin not in CABINS:
                raise ValueError("cabin")
            par = {"from": str(b["from"]).upper()[:3], "to": str(b["to"]).upper()[:3], "date": day.isoformat(), "cabin": cabin,
                   "flex": max(0, min(7, (end - day).days)), "passengers": max(1, min(9, int(b.get("passengers", 1)))),
                   "programs": b.get("programs")}
            kind = "flights"
        if par["programs"] is not None:
            if not isinstance(par["programs"], list) or any(x not in programs() for x in par["programs"]):
                raise ValueError("programs")
    except (KeyError, ValueError, TypeError):
        raise HTTPException(400, "bad search: need from, to, date, cabin or place, check_in") from None
    ests = [e for e in (b.get("estimate") or []) if e in est.config()] if kind == "flights" else []
    atfs = [a for a in (b.get("atf") or []) if programs().get(a, {}).get("atf")] if kind == "flights" else []  # each uses one of 50 monthly calls
    key = {**par, "estimate": ests, "atf": atfs}
    jid = store.job_recent(kind, key, CACHE_S)
    if not jid:
        jid = secrets.token_urlsafe(9)
        raw = {"seats": [], "rooms": [], "estimates": {}}
        if kind == "flights":
            rec = _Rec(seats_client)
            award_search.flight_search(par["from"], par["to"], day, par["cabin"], par["passengers"], par["flex"], client=rec)
            raw["seats"], raw["err"] = rec.items, rec.err
            for e in ests:
                raw["estimates"][e] = {"program": e, **est.estimate(e, par["from"], par["to"], day, client=serp_client())}
            for a in atfs:
                try:
                    r = atf.search(a, par["from"], par["to"], day, par["cabin"])
                except requests.RequestException:
                    r = {"ok": False, "reason": "Award Travel Finder could not be reached"}
                if not r["ok"]:
                    raw.setdefault("atf", {})[a] = r["reason"]
        else:
            rec = _RecRooms(rooms_client)
            award_search.hotel_search(par["place"], ci, par["nights"], 1, client=rec)
            raw["rooms"], raw["err"] = rec.items, rec.err
        store.job_put(jid, kind, key, raw)
    return {"id": jid, "poll": f"/api/v1/search/{jid}"}


@router.get("/search/{jid}")
def get_search(jid: str, request: Request):
    _auth(request)
    job = store.job_get(jid[:32])
    if not job:
        raise HTTPException(404)
    return _build(job)
