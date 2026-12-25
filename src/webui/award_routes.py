"""Pages and extension API for the 34-program search."""
import os
import secrets
import time
from datetime import date, datetime
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlencode, urlsplit

import requests
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from .. import award_search, balances, atf, estimate as est, pace, store
from ..links import build_link, programs
from ..settings import is_configured

router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"), autoescape=True)
CABINS = ["economy", "premium", "business", "first"]
SAFE_REDIRECT_SCHEMES = ("https",)


def _ago(seconds) -> str:
    if seconds is None:
        return "unknown"
    s = int(seconds)
    return f"{s // 86400} d ago" if s >= 86400 else f"{s // 3600} h ago" if s >= 3600 else f"{max(s // 60, 1)} min ago"


templates.env.filters["ago"] = _ago


def _airport(code: str) -> str:
    code = (code or "").strip().upper()
    if len(code) != 3 or not code.isalpha():
        raise ValueError("Airports are three letters, like JFK.")
    return code


def _date(s: str) -> date:
    try:
        return date.fromisoformat(s)
    except ValueError:
        raise ValueError("Pick a date.") from None


def _int(v, lo, hi, default):
    try:
        return min(max(int(v), lo), hi)
    except (TypeError, ValueError):
        return default


@router.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse("index.html", {"request": request, "tab": "flights", "cabins": CABINS,
                                                     "today": date.today().isoformat(), "form": {}, "result": None, "error": None,
                                                     "codes_enabled": bool(os.environ.get("AWARD_CODES_URL"))})


@router.get("/search", response_class=HTMLResponse)
async def search(request: Request):
    q = request.query_params
    form = {"origin": q.get("origin", ""), "dest": q.get("dest", ""), "day": q.get("day", ""), "cabin": q.get("cabin", "business"),
            "people": _int(q.get("people"), 1, 9, 1), "flex": _int(q.get("flex"), 0, 7, 0)}
    result, error = None, (q.get("est") or "")[:160] or None
    try:
        origin, dest, day = _airport(form["origin"]), _airport(form["dest"]), _date(form["day"])
        if form["cabin"] not in CABINS:
            raise ValueError("Pick a cabin.")
        result = award_search.flight_search(origin, dest, day, form["cabin"], form["people"], form["flex"])
    except ValueError as e:
        error = str(e)
    return templates.TemplateResponse("index.html", {"request": request, "tab": "flights", "cabins": CABINS, "today": date.today().isoformat(),
                                                     "form": form, "result": result, "error": error, "codes_enabled": False,
                                                     "goq": _goq(result)})


@router.get("/hotels", response_class=HTMLResponse)
async def hotels(request: Request):
    q = request.query_params
    form = {"location": q.get("location", "").strip()[:80], "day": q.get("day", ""), "nights": _int(q.get("nights"), 1, 5, 1)}
    result, error = None, None
    if q.get("location") or q.get("day"):
        try:
            if not form["location"]:
                raise ValueError("Where are you staying?")
            result = award_search.hotel_search(form["location"], _date(form["day"]), form["nights"])
        except ValueError as e:
            error = str(e)
    return templates.TemplateResponse("index.html", {"request": request, "tab": "hotels", "cabins": CABINS, "today": date.today().isoformat(),
                                                     "form": form, "result": result, "error": error, "codes_enabled": False,
                                                     "goq": _goq(result)})


def _goq(result) -> str:
    q = (result or {}).get("query") or {}
    return urlencode({"o": q.get("origin", ""), "d": q.get("dest", ""), "day": q.get("day", ""), "cab": q.get("cabin", ""), "city": q.get("location", "")})


def _same_origin(request: Request) -> bool:
    # Opening a program counts a visit, so only our own pages may do it.
    return request.headers.get("sec-fetch-site", "") in ("same-origin", "none")


@router.get("/go/{program}")
async def go(program: str, request: Request, o: str = "", d: str = "", day: str = "", city: str = "", cab: str = ""):
    p = programs().get(program)
    if not p or not _same_origin(request):
        raise HTTPException(404)
    st = pace.state(p)
    if not st["ok"]:
        return templates.TemplateResponse("wait.html", {"request": request, "p": p, "st": st}, status_code=429)
    try:
        url = build_link(program, o[:3], d[:3], date.fromisoformat(day) if day else None, city[:80])
    except ValueError:
        raise HTTPException(400)
    if urlsplit(url).scheme not in SAFE_REDIRECT_SCHEMES:
        raise HTTPException(500)
    store.add_visit(program)
    if o and d and day and cab in CABINS:  # the extension files what the page then shows under this search
        store.ctx_set(program, o[:3].upper(), d[:3].upper(), day, cab)
    elif city and day:
        store.ctx_set(program, city[:60], "", day, "room")
    return RedirectResponse(url, status_code=303)


@router.get("/status", response_class=HTMLResponse)
async def status(request: Request):
    proofs = store.proofs()
    rows = []
    for pid, p in programs().items():
        pr = proofs.get(pid)
        rows.append({**p, "pace": pace.state(p), "proof_age": int(time.time() - pr["ts"]) if pr else None,
                     "todo": _todo(p, pr), "method": _METHOD[_method_key(p)]})
    return templates.TemplateResponse("status.html", {"request": request, "rows": rows, "tab": "status"})


_METHOD = {"service": "Service (seats.aero / Rooms.aero), cached", "calendar": "Public calendar, read by the tool",
           "reader": "Browser extension reads the program page", "signin": "Browser extension after you sign in (learn mode)",
           "ban": "Link only. Terms ban automated reading", "none": "Link only"}


def _method_key(p: dict) -> str:
    if p["how"] == "service" and not (p.get("seats") or p.get("rooms")):
        return "none"
    if p["how"] in ("reader", "signin") and p["terms"] == "ban" and not (p.get("seats") or p.get("rooms")):
        return "ban"
    return p["how"]


def _todo(p: dict, pr: Optional[dict]) -> str:
    key = is_configured("seats_aero_api_key")
    if p["how"] == "service":
        return "Add a seats.aero Pro key." if (p.get("seats") or p.get("rooms")) and not key else \
               "Needs a second allowed source." if not (p.get("seats") or p.get("rooms")) else "Nothing. Open the link to confirm the seat."
    if p["terms"] == "ban":
        return "Your call: the terms ban automated reading, so the extension adapter is off."
    if p["terms"] == "unchecked":
        return "Terms not read yet. Adapter stays off until checked."
    if p["how"] == "signin" and not pr:
        return "Sign in, run one search with learn mode on."
    return "Nothing." if pr else "Open the program once with the extension on."


def _need_token(request: Request) -> None:
    want = os.environ.get("AWARD_EXTENSION_TOKEN", "")
    got = request.headers.get("authorization", "").removeprefix("Bearer ")
    if not want:
        raise HTTPException(503, "extension token not set")
    if not secrets.compare_digest(got.encode(), want.encode()):
        raise HTTPException(401)


def clean_rows(rows) -> list:
    """Keep only the fields we show, with plain types. A row needs its own cabin and a real price, or it is dropped."""
    out = []
    for r in (rows or [])[:400]:
        try:
            miles = int(r["miles"])
            if miles <= 0 or r.get("cabin") not in CABINS:
                continue
            out.append({"date": str(date.fromisoformat(str(r["date"])[:10])), "cabin": r["cabin"], "miles": miles,
                        "o": _airport(r["o"]) if r.get("o") else "", "d": _airport(r["d"]) if r.get("d") else "",
                        "taxes": float(r["taxes"]) if r.get("taxes") is not None else None,
                        "currency": str(r.get("currency") or "")[:3], "seats": int(r["seats"]) if r.get("seats") else None,
                        "airlines": [str(a)[:3] for a in (r.get("airlines") or [])][:6], "direct": bool(r.get("direct"))})
        except (KeyError, TypeError, ValueError):
            continue
    return out


def clean_hotel_rows(rows, city: str = "") -> list:
    out = []
    for r in (rows or [])[:400]:
        try:
            pts = int(r["points"])
            if pts <= 0 or not str(r.get("hotel", "")).strip():
                continue
            out.append({"hotel": str(r["hotel"])[:80], "city": str(r.get("city") or city)[:60], "night": str(date.fromisoformat(str(r["night"])[:10])),
                        "points": pts, "room": str(r.get("room") or "")[:40]})
        except (KeyError, TypeError, ValueError):
            continue
    return out


@router.post("/api/ingest")
async def ingest(request: Request):
    """Rows come only from a program-specific parser in the extension (b.parser == program). Proof is set only for valid rows."""
    _need_token(request)
    b = await request.json()
    pid = b.get("program")
    if pid not in programs() or b.get("kind") not in ("flight", "hotel") or b.get("parser") != pid or programs()[pid]["terms"] == "ban":
        raise HTTPException(400, "unknown program or kind, rows not from that program's parser, or terms ban reading")
    origin = "extension"
    if b["kind"] == "hotel":
        groups = {}
        city = (store.ctx_get(pid) or {}).get("o", "")
        for r in clean_hotel_rows(b.get("rows"), city):
            groups.setdefault((r["hotel"].lower(), r["night"]), []).append(r)
        for (name, night), rows in groups.items():
            store.add_obs(pid, "hotel", name, "", night, "room", rows, origin)
    else:
        c = store.ctx_get(pid) or {}
        groups = {}
        for r in clean_rows(b.get("rows")):
            o, d = r.pop("o") or c.get("o"), r.pop("d") or c.get("d")
            if o and d:
                groups.setdefault((o, d, r["date"], r["cabin"]), []).append(r)
        for (o, d, day, cabin), rows in groups.items():
            store.add_obs(pid, "flight", o, d, day, cabin, rows, origin)
    if not groups:
        raise HTTPException(400, "no valid rows (each needs a cabin, a date, a price and a route)")
    store.set_proof(pid, "captured by extension")
    return {"ok": True, "groups": len(groups)}


@router.post("/api/block")
async def block(request: Request):
    _need_token(request)
    b = await request.json()
    if b.get("program") not in programs():
        raise HTTPException(400)
    store.add_block(b["program"], _int(b.get("status"), 0, 999, 0), str(b.get("reason", "")))
    return {"ok": True}


@router.post("/api/balance")
async def balance_seen(request: Request):
    """A balance the page already showed. Program and number only; never for programs whose terms ban reading."""
    _need_token(request)
    b = await request.json()
    p = programs().get(b.get("program"))
    if not p or p["terms"] == "ban" or not isinstance(b.get("amount"), int) or isinstance(b.get("amount"), bool):
        raise HTTPException(400)
    try:
        balances.set_typed(p["id"], b["amount"])
    except ValueError:
        raise HTTPException(400)
    return {"ok": True}


@router.post("/api/visit")
async def visit(request: Request):
    """The extension counts each program page it reads, even ones you opened by hand."""
    _need_token(request)
    b = await request.json()
    p = programs().get(b.get("program"))
    if not p:
        raise HTTPException(400)
    if not store.visits_since(p["id"], 60):  # /go just counted this page when you opened it from a search
        store.add_visit(p["id"])
    return pace.state(p)


@router.get("/api/pace")
async def pace_all(request: Request):
    _need_token(request)
    return {pid: pace.state(p) for pid, p in programs().items()}


@router.get("/api/codes")
async def codes(request: Request):
    """Pass-through to the mailbox Worker so the extension never holds the mailbox token."""
    _need_token(request)
    url, tok = os.environ.get("AWARD_CODES_URL", ""), os.environ.get("AWARD_CODES_TOKEN", "")
    if not (url and tok):
        return JSONResponse({"enabled": False, "codes": [], "confirmations": []})
    try:
        r = requests.get(url, headers={"Authorization": f"Bearer {tok}"}, timeout=10)
        r.raise_for_status()
        j = r.json()
    except (requests.RequestException, ValueError):
        return JSONResponse({"enabled": True, "error": "mailbox unreachable", "codes": [], "confirmations": []})
    return {"enabled": True, "codes": j.get("codes", []), "confirmations": j.get("confirmations", [])}


@router.get("/balances", response_class=HTMLResponse)
async def balances_page(request: Request, saved: str = ""):
    err = balances.pull_mail()
    return templates.TemplateResponse("holdings.html", {"request": request, "tab": "balances", "rows": balances.listing(),
                                                        "mail_on": bool(os.environ.get("AWARD_CODES_URL")), "error": err, "saved": saved})


@router.post("/balances")
async def balances_save(request: Request):
    if not _same_origin(request):
        raise HTTPException(403, "same-origin only")
    form = parse_qs((await request.body()).decode("utf-8", "replace"))
    prog = (form.get("program") or [""])[0]
    raw = (form.get("amount") or [""])[0].replace(",", "").strip()
    try:
        balances.set_typed(prog, int(raw))
    except ValueError:
        raise HTTPException(400, "Enter a whole number of points for a listed program.")
    return RedirectResponse("/balances?saved=" + prog, status_code=303)


@router.post("/estimate")
async def estimate_now(request: Request):
    """Runs one SerpAPI search for Southwest or JetBlue, then returns to the same search page."""
    if not _same_origin(request):
        raise HTTPException(403, "same-origin only")
    f = {k: v[0] for k, v in parse_qs((await request.body()).decode("utf-8", "replace")).items()}
    if f.get("program") not in est.config():
        raise HTTPException(400)
    try:
        o, d, day = _airport(f.get("o")), _airport(f.get("d")), _date(f.get("day", ""))
    except (ValueError, HTTPException):
        raise HTTPException(400, "bad search") from None
    r = est.estimate(f["program"], o, d, day)
    q = urlencode({"origin": o, "dest": d, "day": day.isoformat(), "cabin": f.get("cab") if f.get("cab") in CABINS else "business", "est": "" if r["ok"] else r["reason"][:120]})
    return RedirectResponse("/search?" + q, status_code=303)


@router.post("/atf")
async def atf_now(request: Request):
    """One Award Travel Finder call, then back to the same search page."""
    if not _same_origin(request):
        raise HTTPException(403, "same-origin only")
    f = {k: v[0] for k, v in parse_qs((await request.body()).decode("utf-8", "replace")).items()}
    if not programs().get(f.get("program"), {}).get("atf"):
        raise HTTPException(400)
    try:
        o, d, day = _airport(f.get("o")), _airport(f.get("d")), _date(f.get("day", ""))
    except (ValueError, HTTPException):
        raise HTTPException(400, "bad search") from None
    cab = f.get("cab") if f.get("cab") in CABINS else "business"
    try:
        r = atf.search(f["program"], o, d, day, cab)
    except requests.RequestException:
        r = {"ok": False, "reason": "Award Travel Finder could not be reached"}
    q = urlencode({"origin": o, "dest": d, "day": day.isoformat(), "cabin": cab, "est": "" if r["ok"] else r["reason"][:120]})
    return RedirectResponse("/search?" + q, status_code=303)
