"""Link to open each program's own search. Programs whose terms ban deep links get their normal search page."""
from datetime import date
from typing import Dict, Optional
from urllib.parse import quote

import yaml
from functools import lru_cache
from pathlib import Path

CONFIG = Path(__file__).resolve().parent.parent / "config" / "programs.yml"


@lru_cache(maxsize=1)
def programs() -> Dict[str, dict]:
    return {p["id"]: p for p in yaml.safe_load(CONFIG.read_text())["programs"]}


def build_link(program: str, origin: str = "", dest: str = "", day: Optional[date] = None,
               city: str = "", checkout: Optional[date] = None) -> str:
    p = programs()[program]
    d = day or date.today()
    vals = {"O": quote(origin.upper()), "D": quote(dest.upper()), "date": d.isoformat(), "mdy": d.strftime("%m/%d/%Y"),
            "ymd": d.strftime("%Y%m%d"), "m": f"{d.month:02d}", "y": d.year, "city": quote(city),
            "in": d.isoformat(), "out": (checkout or d).isoformat()}
    return p["link"].format(**vals)


def seats_aero_url(origin: str, destination: str, departure_date: str, cabin: str = "economy") -> str:
    return ("https://seats.aero/search?"
            f"origins={quote(origin.upper())}&destinations={quote(destination.upper())}"
            f"&start_date={quote(departure_date)}&end_date={quote(departure_date)}")
