"""seats.aero partner API client (cached search, trips). Checked against developers.seats.aero, Oct 2026.

Cabin letters: Y economy, W premium, J business, F first. Lists are paged by cursor.
Pro keys may use cached search only; Live Search needs a commercial agreement.
"""
import os
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List, Optional

import requests

API_BASE = "https://seats.aero/partnerapi"
CABIN_LETTER = {"economy": "Y", "premium": "W", "business": "J", "first": "F"}
MAX_PAGES = 5


class SeatsAeroError(Exception):
    """Any failure. status is the HTTP status or None. Never treat this as 'no seats'."""

    def __init__(self, message: str, status: Optional[int] = None):
        super().__init__(message)
        self.status = status


@dataclass
class SeatsAeroAvailability:
    availability_id: str
    origin: str
    destination: str
    departure_date: Optional[date]
    source: str
    cabin_avail: Dict[str, bool] = field(default_factory=dict)
    cabin_cost: Dict[str, int] = field(default_factory=dict)
    cabin_seats: Dict[str, int] = field(default_factory=dict)
    cabin_airlines: Dict[str, List[str]] = field(default_factory=dict)
    cabin_direct: Dict[str, bool] = field(default_factory=dict)
    last_seen: Optional[str] = None


@dataclass
class SeatsAeroTrip:
    cabin: str
    mileage_cost: int
    total_taxes: float  # major units (the API sends minor units)
    taxes_currency: str
    remaining_seats: int
    stops: int
    total_duration: int
    carriers: List[str]
    flight_numbers: List[str]
    departs_at: str
    arrives_at: str
    availability_id: str


def parse_availability(item: dict) -> SeatsAeroAvailability:
    route = item.get("Route") or {}
    d = item.get("Date") or ""
    out = SeatsAeroAvailability(
        availability_id=item.get("ID", ""),
        origin=route.get("OriginAirport", ""),
        destination=route.get("DestinationAirport", ""),
        departure_date=date.fromisoformat(d[:10]) if d else None,
        source=item.get("Source") or route.get("Source", ""),
        last_seen=item.get("UpdatedAt"),
    )
    for name, letter in CABIN_LETTER.items():
        out.cabin_avail[name] = bool(item.get(f"{letter}Available"))
        out.cabin_cost[name] = int(item.get(f"{letter}MileageCost") or 0)
        out.cabin_seats[name] = int(item.get(f"{letter}RemainingSeats") or 0)
        out.cabin_airlines[name] = [a.strip() for a in (item.get(f"{letter}Airlines") or "").split(",") if a.strip()]
        out.cabin_direct[name] = bool(item.get(f"{letter}Direct"))
    return out


def parse_trip(t: dict) -> SeatsAeroTrip:
    return SeatsAeroTrip(
        cabin=t.get("Cabin", ""),
        mileage_cost=int(t.get("MileageCost") or 0),
        total_taxes=int(t.get("TotalTaxes") or 0) / 100.0,
        taxes_currency=t.get("TaxesCurrency") or "USD",
        remaining_seats=int(t.get("RemainingSeats") or 0),
        stops=int(t.get("Stops") or 0),
        total_duration=int(t.get("TotalDuration") or 0),
        carriers=[c.strip() for c in (t.get("Carriers") or "").split(",") if c.strip()],
        flight_numbers=[c.strip() for c in (t.get("FlightNumbers") or "").split(",") if c.strip()],
        departs_at=t.get("DepartsAt", ""),
        arrives_at=t.get("ArrivesAt", ""),
        availability_id=t.get("AvailabilityID", ""),
    )


class SeatsAeroClient:
    def __init__(self, api_key: Optional[str] = None):
        if not api_key:
            from .settings import load_settings
            api_key = load_settings().get("seats_aero_api_key") or os.environ.get("SEATS_AERO_API_KEY")
        if not api_key:
            raise ValueError("No seats.aero key: set SEATS_AERO_API_KEY or save it in settings")
        self.session = requests.Session()
        self.session.headers["Partner-Authorization"] = api_key  # header only, never in URLs or logs

    def _get(self, path: str, params: dict) -> dict:
        try:
            r = self.session.get(f"{API_BASE}{path}", params=params, timeout=30)
        except requests.RequestException as e:
            raise SeatsAeroError(f"network error: {type(e).__name__}") from None
        if r.status_code == 401:
            raise SeatsAeroError("seats.aero rejected the key (401)", 401)
        if r.status_code == 429:
            raise SeatsAeroError("seats.aero rate limit reached (429), try later", 429)
        if r.status_code >= 400:
            raise SeatsAeroError(f"seats.aero error {r.status_code}", r.status_code)
        try:
            return r.json()
        except ValueError:
            raise SeatsAeroError("seats.aero sent something that is not JSON", r.status_code) from None

    def search(self, origin: str, destination: str, start_date: Optional[date] = None,
               end_date: Optional[date] = None, cabins: Optional[List[str]] = None,
               programs: Optional[List[str]] = None, only_direct: bool = False,
               include_filtered: bool = False) -> List[SeatsAeroAvailability]:
        params = {"origin_airport": origin.upper(), "destination_airport": destination.upper(), "take": 500}
        if start_date:
            params["start_date"] = start_date.isoformat()
        if end_date:
            params["end_date"] = end_date.isoformat()
        if cabins:
            params["cabins"] = ",".join(cabins)
        if programs:
            params["sources"] = ",".join(programs)
        if only_direct:
            params["only_direct_flights"] = "true"
        out: List[SeatsAeroAvailability] = []
        for _ in range(MAX_PAGES):
            data = self._get("/search", params)
            out += [parse_availability(i) for i in data.get("data") or []]
            if not data.get("hasMore") or data.get("cursor") is None:
                break
            params["cursor"] = data["cursor"]
        return out

    def get_trip(self, availability_id: str, include_filtered: bool = False) -> Optional[SeatsAeroTrip]:
        params = {"include_filtered": "true"} if include_filtered else {}
        data = self._get(f"/trips/{availability_id}", params).get("data") or []
        return parse_trip(data[0]) if data else None
