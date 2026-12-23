"""Time helpers. An injectable clock makes restaurant hours testable."""
from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
_now_override: datetime | None = None


def set_now_override(value: datetime | None) -> None:
    global _now_override
    _now_override = value


def reset_now_override() -> None:
    set_now_override(None)


def now_utc() -> datetime:
    if _now_override is not None:
        return _now_override.astimezone(timezone.utc)
    return datetime.now(timezone.utc)


def now_ist() -> datetime:
    return now_utc().astimezone(IST)


def ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)
