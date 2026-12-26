"""Shared pytest fixtures. Uses a temporary SQLite database and a fixed clock midday IST."""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

_db_file = Path(tempfile.mkdtemp(prefix="twiggy_test_")) / "test.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_db_file}"
os.environ["ORDER_SIMULATOR_ENABLED"] = "false"
os.environ["JWT_SECRET"] = "test-secret"
os.environ["ENFORCE_OPEN_HOURS"] = "true"
os.environ["ORDER_STAGE_SECONDS"] = "0"
os.environ["GEMINI_API_KEY"] = ""
os.environ["GROQ_API_KEY"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.clock import reset_now_override, set_now_override  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.security import decode_token  # noqa: E402

FIXED_NOW = datetime(2026, 12, 23, 6, 30, tzinfo=timezone.utc)  # 12:00 IST


@pytest.fixture(autouse=True)
def fixed_clock():
    set_now_override(FIXED_NOW)
    yield
    reset_now_override()


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


def eval_user(client: TestClient, diet="veg", allergens=None, city="Bengaluru", budget=500):
    payload = {"diet": diet, "allergens": allergens or [], "city": city, "budget": budget}
    res = client.post("/api/eval/token", json=payload)
    assert res.status_code == 200, res.text
    data = res.json()
    assert set(data.keys()) == {"token"}
    return data["token"]


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def user_for_token(token: str) -> User:
    payload = decode_token(token)
    db = SessionLocal()
    try:
        return db.get(User, int(payload["sub"]))
    finally:
        db.close()


@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def mcp_call(user_id: int, tool: str, **kwargs):
    """Invoke an MCP tool function with the authenticated user context set (as middleware does)."""
    from app import mcp_server

    token = mcp_server.current_mcp_user_id.set(user_id)
    try:
        return getattr(mcp_server, tool)(**kwargs).model_dump()
    finally:
        mcp_server.current_mcp_user_id.reset(token)
