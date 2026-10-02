"""Centralized application configuration using Pydantic Settings.

All tunables (DB connection, external API credentials, concurrency limits,
logging level) are sourced from environment variables / a local .env file so
that nothing environment-specific is hardcoded in application logic.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Database
    database_url: str = "postgresql+asyncpg://stocker:stocker@localhost:5432/stocker"

    # SEC EDGAR
    sec_user_agent: str = "Stocker Phase1 (contact: you@example.com)"
    sec_base_url: str = "https://data.sec.gov"
    sec_www_base_url: str = "https://www.sec.gov"

    # Market data provider (optional enrichment source)
    market_data_api_key: str | None = None
    market_data_base_url: str | None = None

    # Logging
    log_level: str = "INFO"

    # Rate limiting / concurrency for outbound HTTP calls
    api_request_concurrency: int = 5
    api_request_rate_per_second: float = 8.0
    api_request_max_retries: int = 4

    # How many quarters of history to retain/sync per company
    min_quarters_to_sync: int = 12

    # Fundamental score weights (must sum to 100) - centralized so the
    # scoring methodology is configurable without touching calculation code.
    weight_revenue: float = 15.0
    weight_margin: float = 15.0
    weight_fcf: float = 20.0
    weight_eps: float = 15.0
    weight_roic: float = 15.0
    weight_debt: float = 10.0
    weight_cash: float = 10.0


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance (environment is read once)."""
    return Settings()
