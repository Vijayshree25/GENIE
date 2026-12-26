"""Database engine and session helpers."""
from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings, ROOT_DIR


class Base(DeclarativeBase):
    pass


def _make_engine(url: str):
    kwargs: dict = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if url.startswith("sqlite:///./"):
            kwargs["connect_args"] = {"check_same_thread": False}
    return create_engine(url, **kwargs)


engine = _make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _ensure_email_otp_columns() -> None:
    """Lightweight upgrade for existing databases (SQLite/PostgreSQL)."""
    from sqlalchemy import inspect, text

    with engine.begin() as conn:
        if "users" not in inspect(conn).get_table_names():
            return
        existing = {column["name"] for column in inspect(conn).get_columns("users")}
        timestamp = (
            "TIMESTAMP WITH TIME ZONE"
            if engine.dialect.name == "postgresql"
            else "TIMESTAMP"
        )
        additions = {
            "email": "VARCHAR(255)",
            # Existing accounts are treated as already verified; new accounts
            # are inserted explicitly with is_verified=False by the register API.
            "is_verified": "BOOLEAN NOT NULL DEFAULT TRUE",
            "otp_hash": "VARCHAR(128)",
            "otp_expires_at": timestamp,
            "otp_attempts": "INTEGER NOT NULL DEFAULT 0",
            "otp_last_sent_at": timestamp,
            "otp_sent_count": "INTEGER NOT NULL DEFAULT 0",
            "otp_window_started_at": timestamp,
            "area": "VARCHAR(120)",
            "food_preference": "VARCHAR(20)",
            "other_allergies": "TEXT",
            "dietary_preferences": "JSON",
            "other_dietary_preference": "TEXT",
            # Existing accounts already have a profile; new accounts are inserted
            # explicitly with onboarding_completed=False by the register API.
            "onboarding_completed": "BOOLEAN NOT NULL DEFAULT TRUE",
        }
        for name, ddl in additions.items():
            if name not in existing:
                conn.execute(
                    text(f"ALTER TABLE users ADD COLUMN {name} {ddl}")
                )
                if name == "food_preference":
                    conn.execute(
                        text(
                            "UPDATE users SET food_preference = "
                            "CASE WHEN diet = 'jain' THEN 'veg' ELSE diet END"
                        )
                    )
        conn.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users (email)"
            )
        )


def init_db() -> None:
    from . import models  # noqa: F401  (register models)

    Base.metadata.create_all(bind=engine)
    _ensure_email_otp_columns()
