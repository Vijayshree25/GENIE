"""Background order-status simulator loop."""
from __future__ import annotations

import asyncio
import logging

from . import commerce
from .config import settings
from .database import SessionLocal

logger = logging.getLogger("twiggy.simulator")


async def run_simulator(stop_event: asyncio.Event | None = None) -> None:
    """Advance active orders through PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED."""
    logger.info("Order simulator started (stage interval %.1fs)", settings.order_stage_seconds)
    while True:
        if stop_event is not None and stop_event.is_set():
            break
        await asyncio.sleep(1.0)
        db = SessionLocal()
        try:
            changed = commerce.advance_all_orders(db)
            if changed:
                logger.info("Simulator advanced %s order(s)", changed)
        except Exception:
            db.rollback()
            logger.exception("Order simulator iteration failed; will retry")
        finally:
            db.close()
