"""Points held: typed by hand, or read from forwarded program mail through the mailbox Worker.
Unknown is None, never 0. Bank mail is never forwarded or read: banks are typed only."""
import math
import os
import time
from datetime import datetime, timezone
from typing import Optional

import requests

from . import store, transfer_partners as tp
from .links import programs

BANKS = {"chase": "Chase", "amex": "Amex", "bilt": "Bilt"}
STEP = 1000  # banks move points in blocks of 1,000
PULL_EVERY = 3600


def all_ids() -> list:
    return list(programs()) + list(BANKS)


def set_typed(program: str, amount: int, now: Optional[float] = None) -> None:
    if program not in all_ids() or not (0 <= amount <= 100_000_000):
        raise ValueError("bad program or amount")
    now = now or time.time()
    store.set_balance(program, amount, "typed", now, now)


def pull_mail(now: Optional[float] = None, force: bool = False) -> Optional[str]:
    """Hourly pull of mail balances. Returns an error string, or None. Does nothing when the mailbox is not set."""
    url, tok = os.environ.get("AWARD_CODES_URL", ""), os.environ.get("AWARD_CODES_TOKEN", "")
    now = now or time.time()
    if not (url and tok) or (not force and now - store.meta_get("pull") < PULL_EVERY):
        return None
    store.meta_set("pull", now)
    try:
        r = requests.get(url, headers={"Authorization": f"Bearer {tok}"}, timeout=10)
        r.raise_for_status()
        j = r.json()
    except (requests.RequestException, ValueError):
        return "mailbox unreachable"
    for b in j.get("balances", []):
        try:
            d = datetime.strptime(b["mail_date"], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
            if b["program"] in all_ids():
                store.set_balance(b["program"], int(b["balance"]), "mail", d, now)
        except (KeyError, ValueError, TypeError):
            continue
    return None


def listing() -> list:
    have = store.get_balances()
    progs = programs()
    out = []
    for pid in all_ids():
        h = have.get(pid)
        out.append({"id": pid, "name": BANKS.get(pid) or progs[pid]["name"], "bank": pid in BANKS,
                    "amount": h["amount"] if h else None, "source": h["source"] if h else None,
                    "age_s": int(time.time() - h["as_of"]) if h else None,
                    "terms": progs.get(pid, {}).get("terms")})
    return out


def cover(program: str, miles: int, held: dict) -> dict:
    """You hold X, short by Y, and which bank covers Y. held is {id: {amount}}; missing means unknown."""
    h = held.get(program)
    have = h["amount"] if h else None
    if have is None:
        return {"held": None, "short": None, "banks": []}
    short = max(0, miles - have)
    banks = []
    if short:
        for b in tp.banks_for(program):
            need = tp.points_needed(short, b, program)
            if need is None:
                continue
            need = math.ceil(need / STEP) * STEP
            bh = held.get(b)
            banks.append({"bank": b, "need": need, "held": bh["amount"] if bh else None,
                          "covers": None if not bh else bh["amount"] >= need})
    return {"held": have, "short": short, "banks": banks}
