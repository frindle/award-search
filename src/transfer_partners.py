"""Transfer ratios for Chase, Amex and Bilt, read from config/transfer_partners.yml."""
import math
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional

import yaml

CONFIG = Path(__file__).resolve().parent.parent / "config" / "transfer_partners.yml"


@lru_cache(maxsize=1)
def load() -> dict:
    return yaml.safe_load(CONFIG.read_text())


def banks_for(program: str) -> Dict[str, dict]:
    return load()["programs"].get(program) or {}


def effective_ratio(entry: dict, on: Optional[date] = None) -> List[float]:
    """The ratio on a date: a dated change (Hyatt from Bilt) replaces the base one."""
    ch = entry.get("change")
    if ch and (on or date.today()) >= ch["since"]:
        return ch["ratio"]
    return entry["ratio"]


def points_needed(miles: int, bank: str, program: str, on: Optional[date] = None) -> Optional[int]:
    """Bank points to get `miles`, or None when the bank does not transfer there."""
    e = banks_for(program).get(bank)
    if not e or miles <= 0:
        return None
    give, get = effective_ratio(e, on)
    return math.ceil(miles * give / get)


def best_bank(miles: int, program: str, on: Optional[date] = None) -> List[dict]:
    """Every bank that transfers to the program, cheapest first. Conflicts are flagged."""
    out = []
    for bank, e in banks_for(program).items():
        n = points_needed(miles, bank, program, on)
        if n is not None:
            out.append({"bank": bank, "points": n, "time": e.get("time"), "conflict": bool(e.get("conflict")),
                        "note": e.get("note")})
    return sorted(out, key=lambda x: x["points"])


def list_partners() -> List[dict]:
    return [{"id": p, "banks": sorted(b)} for p, b in sorted(load()["programs"].items())]


def ratio_drift(feed: List[dict]) -> List[str]:
    """Warn-only check against the AwardWallet feed rows [{program, bank, ratio:[a,b]}]. Never displays feed data."""
    warns = []
    for row in feed:
        e = banks_for(row.get("program", "")).get(row.get("bank", ""))
        if e and list(row["ratio"]) != list(e["ratio"]):
            warns.append(f"{row['program']}/{row['bank']}: config {e['ratio']} vs feed {row['ratio']}")
    return warns
