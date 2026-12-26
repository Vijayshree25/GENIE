"""Application configuration, loaded from environment variables (.env supported)."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_JWT_SECRET = "dev-only-insecure-secret-change-me"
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
    jwt_secret: str = DEFAULT_JWT_SECRET
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24 * 7
    # Gemini
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.5-flash"
    # Per-request timeout for Gemini calls (milliseconds).
    gemini_timeout_ms: int = 45000
    # Emit an SSE "notice" when the first token takes longer than this (0 disables).
    gemini_slow_notice_seconds: float = 8.0
    # Groq fallback (used only when Gemini is rate-limited, out of quota or
    # temporarily unavailable). OpenAI-compatible API; never hardcode the key.
    groq_api_key: str | None = None
    # Currently supported on Groq and available on the free developer tier;
    # supports streaming and tool calling.
    groq_model: str = "openai/gpt-oss-20b"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_timeout_ms: int = 45000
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
    # Evaluation API (/api/eval/token). Enabled automatically outside
    # production; production is denied unless explicitly enabled with a key.
    eval_token_enabled: bool | None = None
    eval_internal_key: str | None = None
    # Email OTP verification
    # Dedicated key for OTP HMAC hashing. Falls back to JWT_SECRET when unset,
    # but production requires strong secrets either way.
    otp_hmac_secret: str | None = None
    otp_expiry_minutes: int = 5
    otp_max_attempts: int = 5
    otp_resend_cooldown_seconds: int = 60
    otp_max_resends_per_hour: int = 5
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from_email: str | None = None
    smtp_from_name: str = "Twiggy Genie"
    smtp_use_tls: bool = True
    # CORS
    cors_origins: str = "*"

    def validate_production_secrets(self) -> None:
        """Refuse to run production with weak/default signing secrets."""
        if self.environment.strip().lower() not in ("production", "prod"):
            return
        problems: list[str] = []
        if (
            not self.jwt_secret
            or self.jwt_secret == DEFAULT_JWT_SECRET
            or len(self.jwt_secret) < 32
        ):
            problems.append("JWT_SECRET must be set to a strong value (32+ characters).")
        if self.otp_hmac_secret is not None and len(self.otp_hmac_secret) < 32:
            problems.append(
                "OTP_HMAC_SECRET must be at least 32 characters when configured."
            )
        if self.eval_api_enabled and (
            not self.eval_internal_key or len(self.eval_internal_key) < 32
        ):
            problems.append(
                "EVAL_INTERNAL_KEY must be set to a strong value (32+ characters) "
                "when the evaluation API is enabled in production."
            )
        if problems:
            raise RuntimeError("Insecure production configuration: " + " ".join(problems))

    @property
    def eval_api_enabled(self) -> bool:
        if self.eval_token_enabled is not None:
            return bool(self.eval_token_enabled)
        return self.environment.strip().lower() not in ("production", "prod")

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
