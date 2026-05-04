"""Centralised, env-driven configuration.

All knobs that used to live as module-level constants now flow through
this settings object. Override any value via an environment variable
prefixed with `ENRICH_` (e.g. `ENRICH_HTTP_TIMEOUT_SECONDS=30`).
"""
from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ENRICH_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ---- HTTP fetch (scrape step) ----
    http_timeout_seconds: float = Field(default=15.0, gt=0)
    http_connect_timeout_seconds: float = Field(default=5.0, gt=0)
    http_max_redirects: int = Field(default=5, ge=0, le=20)
    http_user_agent: str = (
        "Mozilla/5.0 (compatible; EnrichmentBot/1.0; +https://example.com/bot)"
    )

    # ---- Parse step ----
    parse_max_outbound_links: int = Field(default=10, ge=0, le=100)

    # ---- Security ----
    # Allow URLs that resolve to private / loopback / link-local addresses.
    # MUST stay False in production. Set True only for local development.
    allow_private_addresses: bool = False

    # ---- Logging ----
    log_level: str = "INFO"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
