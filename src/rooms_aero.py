"""Rooms.aero partner API (hotels). Same key and header as seats.aero. Checked against developers.seats.aero, Sep 2026."""
import os
from datetime import date
from typing import List, Optional

import requests

from .seats_aero import SeatsAeroError

API_BASE = "https://rooms.aero/partnerapi"
SOURCES = ["hilton", "hyatt", "ihg", "marriott", "choice", "wyndham", "iprefer"]
SOURCE_TO_PROGRAM = {"iprefer": "i_prefer"}


class RoomsAeroClient:
    def __init__(self, api_key: Optional[str] = None):
        if not api_key:
            from .settings import load_settings
            api_key = load_settings().get("seats_aero_api_key") or os.environ.get("SEATS_AERO_API_KEY")
        if not api_key:
            raise ValueError("No seats.aero key: the same key works on Rooms.aero")
        self.session = requests.Session()
        self.session.headers["Partner-Authorization"] = api_key

    def search(self, location: str, start: date, end: date, nights: Optional[int] = None,
               sources: Optional[List[str]] = None) -> List[dict]:
        params = {"location": location, "start_date": start.isoformat(), "end_date": end.isoformat(),
                  "take": 200, "source": ",".join(sources or SOURCES)}
        if nights:
            params["nights"] = nights
        try:
            r = self.session.get(f"{API_BASE}/search", params=params, timeout=30)
        except requests.RequestException as e:
            raise SeatsAeroError(f"network error: {type(e).__name__}") from None
        if r.status_code in (401, 429) or r.status_code >= 400:
            raise SeatsAeroError(f"rooms.aero error {r.status_code}", r.status_code)
        try:
            return [parse_hotel(i) for i in r.json().get("data") or []]
        except ValueError:
            raise SeatsAeroError("rooms.aero sent something that is not JSON", r.status_code) from None


def parse_hotel(item: dict) -> dict:
    h = item.get("hotel") or {}
    src = h.get("source", "")
    return {
        "program": SOURCE_TO_PROGRAM.get(src, src), "name": h.get("name", ""), "city": h.get("city", ""),
        "country": h.get("country", ""), "category": h.get("award_category"),
        "points": int(item.get("lowest_award_standard") or 0), "suite_points": int(item.get("lowest_award_suite") or 0),
        "cash_minor": int(item.get("lowest_cash_standard") or 0), "currency": item.get("currency_code", ""),
        "date": item.get("standard_date", ""), "nights": int(item.get("standard_nights") or 0),
        "cpp": item.get("cpp"), "checked": item.get("last_checked_at", ""),
    }
