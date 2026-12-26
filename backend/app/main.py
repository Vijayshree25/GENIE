"""FastAPI application entrypoint.

Mounts the REST commerce API, the MCP Streamable HTTP endpoint at /mcp and starts the
order-status simulator. Run with:  uvicorn app.main:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import router as api_router
from .config import settings
from .database import SessionLocal, init_db
from .mcp_server import build_mcp_app, mcp
from .seed import ensure_demo_user, seed_database
from .simulator import run_simulator

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("twiggy.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.validate_production_secrets()
    init_db()
    db = SessionLocal()
    try:
        counts = seed_database(db)
        ensure_demo_user(db)
        logger.info("Dataset ready: %s", counts)
    finally:
        db.close()

    # Warm the Gemini client and MCP tool declarations so the first chat request
    # does not pay for TLS/SSL context creation or tool discovery.
    try:
        from .agent import warm_up as warm_up_agent

        await warm_up_agent()
    except Exception:  # pragma: no cover - never block startup on warm-up
        logger.warning("Agent warm-up failed", exc_info=True)

    simulator_task: asyncio.Task | None = None
    if settings.order_simulator_enabled:
        simulator_task = asyncio.create_task(run_simulator())

    # FastMCP's Streamable HTTP session manager must run inside the parent lifespan.
    async with mcp.session_manager.run():
        try:
            yield
        finally:
            if simulator_task is not None:
                simulator_task.cancel()
                try:
                    await simulator_task
                except (asyncio.CancelledError, Exception):
                    pass


app = FastAPI(
    title="Twiggy Genie API",
    version="1.0.0",
    description=(
        "Twiggy Commerce API + Twiggy MCP server (/mcp) + Genie AI agent. "
        "MCP exposes exactly eight tools over Streamable HTTP with bearer authentication."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)

app.include_router(api_router)

# MCP Streamable HTTP endpoint (path /mcp) with bearer-auth middleware.
app.mount("/", build_mcp_app(), name="mcp")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=False)
