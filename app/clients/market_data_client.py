"""Market-data provider abstraction (Phase 1 enrichment source).

SEC EDGAR does not conveniently expose sector/industry classification (only
a numeric SIC code) and has no concept of "listed companies by exchange"
beyond the ticker/exchange mapping file already used in
``app.clients.sec_client``. This module provides a swappable
``MarketDataProvider`` so a real commercial vendor (e.g. a market-data API)
can be plugged in later without touching services or API code.

Phase 1 ships two implementations:

- ``NullMarketDataProvider``: the default when no API key is configured.
  Returns empty/None results everywhere; callers must treat sector/industry
  as optional and continue processing (never crash the pipeline for one
  company's missing enrichment data).
- ``HttpMarketDataProvider``: a generic JSON/REST adapter. The exact
  request/response shape is vendor-specific; this implementation documents
  its assumptions clearly and is intended to be adjusted to match whichever
  vendor is selected in a later phase.
"""

from __future__ import annotations

from typing import Any

import httpx

from app.calculations.models import QuarterlyFinancials
from app.clients.base import MarketDataProvider, NormalizedCompany, NormalizedCompanyProfile
from app.clients.http_utils import RateLimiter, retryable_request
from app.core.config import Settings, get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class NullMarketDataProvider(MarketDataProvider):
    """No-op provider used when no market-data vendor is configured."""

    async def get_listed_companies(self) -> list[NormalizedCompany]:
        return []

    async def get_company_profile(self, ticker: str) -> NormalizedCompanyProfile | None:
        return None

    async def get_quarterly_financials(
        self, ticker: str, limit_quarters: int = 12
    ) -> list[QuarterlyFinancials]:
        return []


class HttpMarketDataProvider(MarketDataProvider):
    """Generic REST adapter for an external market-data vendor.

    Assumes a simple JSON response shape:
    - ``GET {base_url}/profile/{ticker}?apikey=...`` -> ``{"sector": str,
      "industry": str}``

    Adjust the request paths / response parsing in this class to match the
    real vendor selected for production use; the rest of the application
    only depends on the ``MarketDataProvider`` interface.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        if not self._settings.market_data_base_url or not self._settings.market_data_api_key:
            raise ValueError(
                "HttpMarketDataProvider requires MARKET_DATA_BASE_URL and "
                "MARKET_DATA_API_KEY to be configured."
            )
        self._client = httpx.AsyncClient(timeout=30.0)
        self._rate_limiter = RateLimiter(self._settings.api_request_rate_per_second)

    async def close(self) -> None:
        await self._client.aclose()

    async def _get_json(self, url: str, params: dict[str, Any]) -> Any:
        @retryable_request(self._settings.api_request_max_retries)
        async def _do_request() -> Any:
            await self._rate_limiter.acquire()
            response = await self._client.get(url, params=params)
            response.raise_for_status()
            return response.json()

        return await _do_request()

    async def get_listed_companies(self) -> list[NormalizedCompany]:
        # Phase 1: SEC's ticker/exchange file is the primary universe
        # source (see market_universe_service); this is left unimplemented
        # for the generic adapter.
        return []

    async def get_company_profile(self, ticker: str) -> NormalizedCompanyProfile | None:
        try:
            url = f"{self._settings.market_data_base_url}/profile/{ticker}"
            data = await self._get_json(url, {"apikey": self._settings.market_data_api_key})
        except httpx.HTTPError as exc:
            logger.warning("Market data profile lookup failed for %s: %s", ticker, exc)
            return None

        if not data:
            return None
        record = data[0] if isinstance(data, list) else data
        return NormalizedCompanyProfile(
            ticker=ticker,
            sector=record.get("sector"),
            industry=record.get("industry"),
        )

    async def get_quarterly_financials(
        self, ticker: str, limit_quarters: int = 12
    ) -> list[QuarterlyFinancials]:
        # Phase 1: SEC XBRL company facts is the primary financials source
        # (see financial_data_service); this fallback is left unimplemented
        # for the generic adapter until a specific vendor is selected.
        return []


def get_market_data_provider(settings: Settings | None = None) -> MarketDataProvider:
    """Factory returning the configured provider, defaulting to the no-op
    implementation when no vendor credentials are present."""
    settings = settings or get_settings()
    if settings.market_data_api_key and settings.market_data_base_url:
        return HttpMarketDataProvider(settings)
    logger.info("No market data provider configured; using NullMarketDataProvider.")
    return NullMarketDataProvider()
