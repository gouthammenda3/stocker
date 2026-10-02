"""Market-price provider abstraction (Phase 2).

SEC EDGAR does not publish stock prices, so a market-price data source is
required for Phase 2's valuation metrics (market cap, P/E, EV/EBITDA,
Price/FCF, etc. all depend on a current or historical share price).

Phase 2 ships two implementations:

- ``NullPriceDataProvider``: the default when no price-data provider is
  configured. Returns no prices; callers (``sync_market_prices``) must log
  and skip rather than fabricate a price. Matches Phase 1's
  ``NullMarketDataProvider`` philosophy.
- ``StooqPriceDataProvider``: a free, no-API-key daily-close data source
  (https://stooq.com), documented as an illustrative example rather than a
  production guarantee. **Split-adjustment policy**: Stooq daily closes
  are generally adjusted for stock splits but are NOT adjusted for
  dividends -- verify independently before relying on this for production
  use (see README "Known Limitations"). No unit or integration test in
  this project exercises Stooq over the network; it is never invoked from
  the test suite.
"""

from __future__ import annotations

import csv
import io
from datetime import date, datetime

import httpx

from app.clients.base import PriceDataProvider, PriceObservation
from app.clients.http_utils import RateLimiter, retryable_request
from app.core.config import Settings, get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class NullPriceDataProvider(PriceDataProvider):
    """No-op provider used when no price-data vendor is configured."""

    async def get_current_price(self, ticker: str) -> PriceObservation | None:
        return None

    async def get_historical_prices(
        self, ticker: str, start_date: date, end_date: date
    ) -> list[PriceObservation]:
        return []


class StooqPriceDataProvider(PriceDataProvider):
    """Daily-close price provider backed by stooq.com's free CSV export."""

    _CSV_URL = "https://stooq.com/q/d/l/"

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._client = httpx.AsyncClient(timeout=30.0)
        self._rate_limiter = RateLimiter(self._settings.api_request_rate_per_second)

    async def __aenter__(self) -> "StooqPriceDataProvider":
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.close()

    async def close(self) -> None:
        await self._client.aclose()

    @staticmethod
    def _symbol(ticker: str) -> str:
        return f"{ticker.lower()}.us"

    @staticmethod
    def _parse_csv(text: str) -> list[dict[str, str]]:
        """Stooq returns a bare ``N/A`` (no CSV header) for unknown
        symbols; treat anything without the expected header as empty."""
        if not text or not text.lstrip().startswith("Date,"):
            return []
        return list(csv.DictReader(io.StringIO(text)))

    async def _fetch_rows(self, ticker: str, *, interval: str = "d") -> list[dict[str, str]]:
        @retryable_request(self._settings.api_request_max_retries)
        async def _do_request() -> str:
            await self._rate_limiter.acquire()
            response = await self._client.get(
                self._CSV_URL, params={"s": self._symbol(ticker), "i": interval}
            )
            response.raise_for_status()
            return response.text

        text = await _do_request()
        return self._parse_csv(text)

    @staticmethod
    def _row_to_observation(row: dict[str, str]) -> PriceObservation | None:
        try:
            return PriceObservation(
                price_date=datetime.strptime(row["Date"], "%Y-%m-%d").date(),
                close_price=float(row["Close"]),
            )
        except (KeyError, ValueError):
            return None

    async def get_current_price(self, ticker: str) -> PriceObservation | None:
        rows = await self._fetch_rows(ticker)
        if not rows:
            logger.warning("No Stooq price data available for %s", ticker)
            return None
        observation = self._row_to_observation(rows[-1])
        if observation is None:
            logger.warning("Failed to parse Stooq quote for %s", ticker)
        return observation

    async def get_historical_prices(
        self, ticker: str, start_date: date, end_date: date
    ) -> list[PriceObservation]:
        rows = await self._fetch_rows(ticker)
        observations: list[PriceObservation] = []
        for row in rows:
            observation = self._row_to_observation(row)
            if observation is None:
                continue
            if start_date <= observation.price_date <= end_date:
                observations.append(observation)
        return observations


def get_price_data_provider(settings: Settings | None = None) -> PriceDataProvider:
    """Factory returning the configured provider, defaulting to Stooq when
    enabled (default), else the no-op implementation."""
    settings = settings or get_settings()
    if settings.price_data_provider == "stooq":
        return StooqPriceDataProvider(settings)
    logger.info("No price data provider configured; using NullPriceDataProvider.")
    return NullPriceDataProvider()
