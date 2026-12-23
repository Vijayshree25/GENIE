"""Restaurant operating-hours helpers (IST, supports overnight windows)."""
from __future__ import annotations

from datetime import time

from .clock import now_ist
from .config import settings
from .models import Restaurant


def parse_hours(open_hours: str) -> tuple[time, time] | None:
    try:
        start_s, end_s = open_hours.split("-")
        sh, sm = (int(x) for x in start_s.split(":"))
        eh, em = (int(x) for x in end_s.split(":"))
        return time(sh, sm), time(eh, em)
    except (ValueError, AttributeError):
        return None


def within_open_hours(open_hours: str, current: time | None = None) -> bool:
    parsed = parse_hours(open_hours)
    if parsed is None:
        return False
    start, end = parsed
    now_t = current or now_ist().time()
    if start <= end:
        return start <= now_t < end
    # Overnight window, e.g. 18:00-02:00
    return now_t >= start or now_t < end


def is_restaurant_open(restaurant: Restaurant) -> bool:
    if not restaurant.is_open:
        return False
    if not settings.enforce_open_hours:
        return True
    return within_open_hours(restaurant.open_hours)


def closure_reason(restaurant: Restaurant) -> str:
    if not restaurant.is_open:
        return "Restaurant is currently closed and cannot accept orders."
    if settings.enforce_open_hours and not within_open_hours(restaurant.open_hours):
        return f"Restaurant is outside its operating hours ({restaurant.open_hours} IST)."
    return ""
