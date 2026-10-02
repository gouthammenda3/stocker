"""Quarterly fundamentals ingestion: fetch from SEC, normalize, compute
derived cash-flow figures, and persist.

Processes one company at a time and is tolerant of individual-company
failures (missing CIK, provider error, missing fields) so a single bad
company never aborts the overall sync; see ``sync_all_financials`` for the
multi-company orchestration and summary reporting.
"""

from __future__ import annotations

import asyncio

from app.calculations.cashflow import calculate_fcf
from app.clients.sec_client import SECClient
from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.db.models.company import Company
from app.db.session import AsyncSessionLocal
from app.repositories.company_repository import CompanyRepository
from app.repositories.financial_repository import FinancialRepository
from app.services.common import CompanyProcessingStatus, IngestionSummary

logger = get_logger(__name__)

#: Fields considered essential for scoring; a quarter missing any of these
#: is still persisted (partial data is better than none) but the company's
#: overall sync status is downgraded to PARTIAL and the gap is logged.
_ESSENTIAL_FIELDS = ("revenue", "operating_income", "net_income", "operating_cash_flow")


async def sync_company_financials(
    sec_client: SECClient,
    *,
    company_id: int,
    ticker: str,
    cik: str | None,
    max_quarters: int,
) -> CompanyProcessingStatus:
    """Fetch, normalize, and persist one company's quarterly history."""
    if not cik:
        logger.warning("Skipping %s: no CIK on file (cannot query SEC EDGAR)", ticker)
        return CompanyProcessingStatus.FAILED

    try:
        quarters = await sec_client.get_normalized_quarterly_financials(cik, max_quarters=max_quarters)
    except Exception:
        logger.exception("Failed to fetch financials for %s (cik=%s)", ticker, cik)
        return CompanyProcessingStatus.FAILED

    if not quarters:
        logger.warning("No quarterly financial data found for %s (cik=%s)", ticker, cik)
        return CompanyProcessingStatus.FAILED

    had_missing_fields = False
    persist_failures = 0
    async with AsyncSessionLocal() as session:
        repo = FinancialRepository(session)
        for quarter in quarters:
            fcf = calculate_fcf(quarter.operating_cash_flow, quarter.capital_expenditures)
            missing = [f for f in _ESSENTIAL_FIELDS if getattr(quarter, f) is None]
            if missing:
                had_missing_fields = True
                logger.info(
                    "%s FY%dQ%d missing fields: %s",
                    ticker,
                    quarter.fiscal_year,
                    quarter.fiscal_quarter,
                    missing,
                )
            try:
                await repo.upsert_quarter(company_id, quarter, free_cash_flow=fcf)
            except Exception:
                persist_failures += 1
                logger.exception(
                    "Failed to persist FY%dQ%d for %s", quarter.fiscal_year, quarter.fiscal_quarter, ticker
                )
        await session.commit()

    if persist_failures == len(quarters):
        return CompanyProcessingStatus.FAILED
    if had_missing_fields or persist_failures:
        return CompanyProcessingStatus.PARTIAL
    return CompanyProcessingStatus.SUCCESS


async def sync_all_financials(
    *, max_quarters: int | None = None, settings: Settings | None = None
) -> IngestionSummary:
    """Sync quarterly financials for every active NYSE company, bounding
    outbound concurrency via ``api_request_concurrency``."""
    settings = settings or get_settings()
    max_quarters = max_quarters or settings.min_quarters_to_sync
    summary = IngestionSummary()

    async with AsyncSessionLocal() as session:
        companies = await CompanyRepository(session).list_companies(
            exchange="NYSE", active_only=True, limit=1_000_000, offset=0
        )

    semaphore = asyncio.Semaphore(settings.api_request_concurrency)

    async with SECClient(settings) as sec_client:

        async def _process(company: Company) -> None:
            async with semaphore:
                status = await sync_company_financials(
                    sec_client,
                    company_id=company.id,
                    ticker=company.ticker,
                    cik=company.cik,
                    max_quarters=max_quarters,
                )
                summary.record(status)

        await asyncio.gather(*(_process(c) for c in companies))

    logger.info("Financial sync summary:\n%s", summary.as_report())
    return summary
