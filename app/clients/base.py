"""Provider-agnostic interfaces and normalized DTOs for external data sources.

Nothing outside `app.clients` should ever see raw vendor JSON: every client
implementation normalizes its provider's response shape into these
dataclasses before handing data to the service layer. This lets a future
swap of the market-data vendor (or an additional SEC-alternative provider)
happen without touching services, repositories, or API code.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date

from app.calculations.models import QuarterlyFinancials


@dataclass(frozen=True, slots=True)
class NormalizedCompany:
    """A single listed security as reported by a universe/listing source."""

    ticker: str
    company_name: str
    exchange: str
    cik: str | None = None
    sector: str | None = None
    industry: str | None = None
    active: bool = True


@dataclass(frozen=True, slots=True)
class NormalizedCompanyProfile:
    """Enrichment data (sector/industry/etc.) for a single company."""

    ticker: str
    sector: str | None
    industry: str | None


@dataclass(frozen=True, slots=True)
class FilingMetadata:
    """A single SEC filing entry (10-K/10-Q/etc.)."""

    form: str
    filing_date: date
    accession_number: str
    period_of_report: date | None = None
    primary_document: str | None = None


class MarketDataProvider(ABC):
    """Abstraction for a market-data vendor supplying data SEC does not
    conveniently expose (primarily sector/industry classification in Phase
    1). Concrete implementations are swappable without touching business
    logic; see ``app.clients.market_data_client``.
    """

    @abstractmethod
    async def get_listed_companies(self) -> list[NormalizedCompany]:
        """Return the provider's view of listed companies (optional; may be
        unsupported by a given provider, in which case SEC data is used as
        the primary universe source and this becomes a no-op/empty list)."""

    @abstractmethod
    async def get_company_profile(self, ticker: str) -> NormalizedCompanyProfile | None:
        """Return sector/industry enrichment for a single ticker, or None."""

    @abstractmethod
    async def get_quarterly_financials(
        self, ticker: str, limit_quarters: int = 12
    ) -> list[QuarterlyFinancials]:
        """Return normalized quarterly financials (fallback/alternative to
        SEC data; may be unsupported, returning an empty list)."""
