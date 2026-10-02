"""NYSE common-stock universe retrieval and filtering.

SEC's ``company_tickers_exchange.json`` lists every ticker SEC has on file
with its reported exchange, but it does **not** classify the security type
(common stock vs. ETF, warrant, preferred, rights, unit, etc.). This module
applies explicit, documented heuristics — primarily ticker-suffix
conventions and company-name keyword matching — to approximate "common
operating-company equities" for Phase 1.

These are heuristics, not a perfect classification; false positives/
negatives are possible and are a documented Phase 1 limitation (see
README). Filtering logic is intentionally kept in pure, DB/network-free
functions so it can be exhaustively unit tested.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from app.clients.base import NormalizedCompany
from app.clients.sec_client import SECClient
from app.core.logging import get_logger
from app.db.session import AsyncSessionLocal
from app.repositories.company_repository import CompanyRepository

logger = get_logger(__name__)

TARGET_EXCHANGE = "NYSE"


class ExclusionReason(str, Enum):
    WARRANT = "WARRANT"
    RIGHTS = "RIGHTS"
    PREFERRED = "PREFERRED"
    UNIT = "UNIT"
    FUND_OR_ETF = "FUND_OR_ETF"
    TEST_SYMBOL = "TEST_SYMBOL"
    WRONG_EXCHANGE = "WRONG_EXCHANGE"
    MISSING_TICKER_OR_NAME = "MISSING_TICKER_OR_NAME"


#: Ticker suffix -> exclusion reason. Suffixes are matched after splitting
#: the ticker on '.' or '-' (the conventional separators exchanges use for
#: non-common-stock security classes, e.g. "ABC.WS", "ABC-WT", "ABC.U").
_SUFFIX_EXCLUSIONS: dict[str, ExclusionReason] = {
    "WS": ExclusionReason.WARRANT,
    "WT": ExclusionReason.WARRANT,
    "W": ExclusionReason.WARRANT,
    "RT": ExclusionReason.RIGHTS,
    "R": ExclusionReason.RIGHTS,
    "U": ExclusionReason.UNIT,
    "UN": ExclusionReason.UNIT,
}
#: Preferred-share suffixes commonly look like "PR", "PRA", "PRB", ... or a
#: single trailing letter after "PR".
_PREFERRED_PREFIX = "PR"

#: Well-known SEC/exchange test symbols (not real operating companies).
_TEST_TICKERS = {"ZVZZT", "ZVV", "ZXZZT", "ZWZZT", "ZBZX", "ZIEXT", "ZXYZ"}

#: Company-name substrings (case-insensitive) indicating a fund/ETF/other
#: pooled investment vehicle rather than an operating company. Deliberately
#: narrow (e.g. plain "Trust" is NOT included) since many legitimate
#: operating companies -- especially REITs -- use "Trust" in their legal
#: name.
_NAME_EXCLUDE_KEYWORDS = [
    "ETF",
    " FUND",
    "INDEX FUND",
    "CLOSED-END FUND",
    "SPDR",
    "ISHARES",
    "PROSHARES",
    "DIREXION",
    "VANECK",
    "WISDOMTREE",
    "INVESCO",
    " PORTFOLIO",
    "UNIT INVESTMENT TRUST",
    "EXCHANGE TRADED",
]


@dataclass(slots=True)
class FilterResult:
    included: list[NormalizedCompany] = field(default_factory=list)
    excluded: list[tuple[NormalizedCompany, ExclusionReason]] = field(default_factory=list)

    def exclusion_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for _company, reason in self.excluded:
            counts[reason.value] = counts.get(reason.value, 0) + 1
        return counts


def _split_ticker_suffix(ticker: str) -> tuple[str, str | None]:
    for sep in (".", "-"):
        if sep in ticker:
            base, _, suffix = ticker.partition(sep)
            return base, suffix.upper()
    return ticker, None


def classify_exclusion(company: NormalizedCompany) -> ExclusionReason | None:
    """Return why a company should be excluded from the common-stock
    universe, or ``None`` if it should be included."""
    if not company.ticker or not company.company_name:
        return ExclusionReason.MISSING_TICKER_OR_NAME

    ticker_upper = company.ticker.upper()
    if ticker_upper in _TEST_TICKERS:
        return ExclusionReason.TEST_SYMBOL

    _base, suffix = _split_ticker_suffix(ticker_upper)
    if suffix:
        if suffix in _SUFFIX_EXCLUSIONS:
            return _SUFFIX_EXCLUSIONS[suffix]
        if suffix.startswith(_PREFERRED_PREFIX):
            return ExclusionReason.PREFERRED

    name_upper = company.company_name.upper()
    if any(keyword in name_upper for keyword in _NAME_EXCLUDE_KEYWORDS):
        return ExclusionReason.FUND_OR_ETF

    return None


def filter_common_stock_universe(
    companies: list[NormalizedCompany], *, target_exchange: str = TARGET_EXCHANGE
) -> FilterResult:
    """Apply exchange + common-stock heuristics, returning both the
    included set and a breakdown of why each excluded entry was dropped
    (used for logging and ingestion summaries)."""
    result = FilterResult()
    for company in companies:
        if company.exchange != target_exchange:
            result.excluded.append((company, ExclusionReason.WRONG_EXCHANGE))
            continue
        reason = classify_exclusion(company)
        if reason is not None:
            result.excluded.append((company, reason))
        else:
            result.included.append(company)
    return result


@dataclass(slots=True)
class UniverseSyncSummary:
    fetched: int = 0
    included: int = 0
    excluded: int = 0
    created: int = 0
    updated: int = 0
    deactivated: int = 0
    exclusion_breakdown: dict[str, int] = field(default_factory=dict)


async def sync_nyse_universe(sec_client: SECClient) -> UniverseSyncSummary:
    """Fetch the NYSE common-stock universe from SEC and persist it.

    Companies previously marked active but no longer present in the latest
    fetch are marked inactive (soft delete) rather than removed, preserving
    their historical financial/score data.
    """
    logger.info("Fetching ticker/exchange universe from SEC EDGAR")
    all_companies = await sec_client.get_company_tickers_exchange()
    filtered = filter_common_stock_universe(all_companies)

    logger.info(
        "Universe filtering: fetched=%d included=%d excluded=%d breakdown=%s",
        len(all_companies),
        len(filtered.included),
        len(filtered.excluded),
        filtered.exclusion_counts(),
    )

    summary = UniverseSyncSummary(
        fetched=len(all_companies),
        included=len(filtered.included),
        excluded=len(filtered.excluded),
        exclusion_breakdown=filtered.exclusion_counts(),
    )

    async with AsyncSessionLocal() as session:
        repo = CompanyRepository(session)
        kept_tickers: set[str] = set()
        for company in filtered.included:
            try:
                _record, created = await repo.upsert(company)
                kept_tickers.add(company.ticker)
                if created:
                    summary.created += 1
                else:
                    summary.updated += 1
            except Exception:
                logger.exception("Failed to upsert company %s", company.ticker)

        summary.deactivated = await repo.mark_inactive_except(
            kept_tickers, exchange=TARGET_EXCHANGE
        )
        await session.commit()

    logger.info(
        "NYSE universe sync complete: created=%d updated=%d deactivated=%d",
        summary.created,
        summary.updated,
        summary.deactivated,
    )
    return summary
