"""Application configuration, loaded from environment variables (.env supported)."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]
# DATA_DIR can be overridden (for example in the Docker image, where data/ is copied to /data).
DATA_DIR = Path(os.getenv("DATA_DIR") or (ROOT_DIR / "data"))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(ROOT_DIR / ".env", ROOT_DIR / "backend" / ".env"), extra="ignore"
    )

    app_name: str = "Twiggy Genie"
    environment: str = "development"
    # SQLite by default for local dev/tests; set a PostgreSQL URL in production.
    database_url: str = f"sqlite:///{ROOT_DIR / 'twiggy.db'}"
    # Auth
    jwt_secret: str = "dev-only-insecure-secret-change-me"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24 * 7
    # Gemini
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.5-flash"
    # Per-request timeout for Gemini calls (milliseconds).
    gemini_timeout_ms: int = 45000
    # Emit an SSE "notice" when the first token takes longer than this (0 disables).
    gemini_slow_notice_seconds: float = 8.0
    # Base URL the agent uses to reach its own MCP endpoint (defaults to the request URL).
    mcp_base_url: str | None = None
    # Timeout (seconds) for the agent's MCP connection and tool calls.
    mcp_timeout_seconds: float = 30.0
    # Agent conversation budget (keeps prompts small and first tokens fast).
    agent_history_messages: int = 8
    agent_history_chars: int = 4000
    # Answer greetings locally instead of calling Gemini + MCP.
    agent_fast_path_enabled: bool = True
    # Commerce rules
    enforce_open_hours: bool = True
    confirmation_ttl_seconds: int = 600
    order_stage_seconds: float = 6.0
    order_simulator_enabled: bool = True
    hard_budget_limit: float = 2000.0
    # CORS
    cors_origins: str = "*"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
