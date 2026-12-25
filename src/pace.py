"""Pace limits from the research report (cautious settings, not measured limits).

Every visit to a program page is counted. A 403, 429 or 503 stops that program for 15 minutes;
a second one within a day stops it until tomorrow. Nothing retries past a block.
"""
import time
from typing import Optional

from . import store

# gap seconds, per hour, per day
LIMITS = {"public": (10, 20, 60), "signed_in": (30, 10, 30), "hotel": (15, 30, 100)}
BLOCK_PAUSE = 900
DAY = 86400


def tier(program: dict) -> str:
    if program["kind"] == "hotel":
        return "hotel"
    return "signed_in" if program["how"] == "signin" else "public"


def state(program: dict, now: Optional[float] = None) -> dict:
    """{ok, wait_s, reason, today, day_limit}. ok False means do not open the program page now."""
    now = now or time.time()
    gap, per_hour, per_day = LIMITS[tier(program)]
    pid = program["id"]
    day = store.visits_since(pid, DAY, now)
    out = {"ok": True, "wait_s": 0, "reason": "", "today": len(day), "day_limit": per_day}
    blocks = store.blocks_since(pid, DAY, now)
    if len(blocks) >= 2:
        return {**out, "ok": False, "wait_s": int(blocks[0] + DAY - now), "reason": "blocked twice today, stopped until tomorrow"}
    if blocks and now - blocks[-1] < BLOCK_PAUSE:
        return {**out, "ok": False, "wait_s": int(blocks[-1] + BLOCK_PAUSE - now), "reason": "the program blocked a request, paused 15 minutes"}
    if len(day) >= per_day:
        return {**out, "ok": False, "wait_s": int(day[0] + DAY - now), "reason": "daily limit reached"}
    hour = [t for t in day if now - t < 3600]
    if len(hour) >= per_hour:
        return {**out, "ok": False, "wait_s": int(hour[0] + 3600 - now), "reason": "hourly limit reached"}
    if day and now - day[-1] < gap:
        return {**out, "ok": False, "wait_s": int(day[-1] + gap - now) + 1, "reason": "too soon after the last visit"}
    return out
