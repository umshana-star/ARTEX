"""Configuration — all settings read from environment variables.

No secrets are hardcoded. See backend/.env.example.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ARTEX_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: Literal["dev", "test", "prod"] = "dev"
    database_url: str = "sqlite:///./artex.db"

    # Postgres connection pool. Ignored for SQLite, which has no pool of this
    # shape. See docs/POSTGRES.md for what each value costs.
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_pool_recycle: int = 1800          # seconds; shorter than any usual proxy idle cut
    db_pool_pre_ping: bool = True

    # Run `alembic upgrade head` during startup. The API container sets this to 1
    # so a fresh database is brought to the current revision before one request.
    run_migrations: bool = False

    # Browser origins allowed to call the API directly (comma-separated).
    # Default: the local web app only. The production web app proxies same-origin,
    # so this list can stay empty there.
    cors_origins: str = "http://localhost:3000"

    # AI layer
    ai_mode: Literal["offline", "auto"] = "offline"
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-fable-5-2"
    modal_research_url: str | None = None
    modal_coder_url: str | None = None
    modal_reviewer_url: str | None = None

    # Optional path to a JSON model registry file (add/replace/disable models
    # after deployment without touching code). See docs/ADD_A_MODEL.md.
    models_config: str | None = None

    # Budget guard (USD)
    budget_monthly_usd: float = 100.0
    budget_per_assessment_usd: float = 20.0

    # Operator authentication (single designated operator; see docs/SECURITY.md).
    # Bootstrap seeding: if both are set and no operator exists, one is created.
    operator_username: str | None = None
    operator_password: str | None = None            # bootstrap only; rotate after first login
    session_ttl_minutes: int = 720                  # server-side session lifetime

    # Key material for write-only secret settings (AES-GCM). If unset, a local
    # 0600 key file is generated so secrets are never stored in plaintext.
    evidence_key: str | None = None
    secret_key_file: str = ".artex-secret.key"

    # Login throttling (per username + client IP).
    login_max_attempts: int = 5
    login_window_seconds: int = 300
    login_lockout_seconds: int = 300

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
