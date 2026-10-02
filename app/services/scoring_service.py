"""Computes and persists each company's ``FundamentalScore`` from its
stored quarterly history. Never overwrites prior scores: every run inserts
a new, dated row so score history is preserved for later trend analysis /
backtesting.
"""

from __future__ import annotations

import asyncio
from datetime import date

from app.calculations.scoring import calculate_fundamental_score
from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.db.models.company import Company
from app.db.session import AsyncSessionLocal
from app.repositories.company_repository import CompanyRepository
from app.repositories.financial_repository import FinancialRepository
from app.repositories.score_repository import ScoreRepository
from app.services.common import CompanyProcessingStatus, IngestionSummary
from app.services.fundamental_analysis_service import build_fundamental_inputs

logger = get_logger(__name__)

#: Below this many quarters of history, component calculations still run
#: (degrading gracefully to neutral/INSUFFICIENT_DATA signals) but the
#: overall company result is reported as PARTIAL rather than SUCCESS.
MIN_QUARTERS_FOR_FULL_CONFIDENCE = 8


async def calculate_company_score(
    company_id: int, ticker: str, settings: Settings
) -> CompanyProcessingStatus:
    async with AsyncSessionLocal() as session:
        quarters = await FinancialRepository(session).list_quarters(company_id)

        if not quarters:
            logger.warning("Skipping score for %s: no financial history available", ticker)
            return CompanyProcessingStatus.FAILED

        inputs = build_fundamental_inputs(quarters)
        if inputs is None:  # pragma: no cover - guarded by the check above
            return CompanyProcessingStatus.FAILED

        try:
            result = calculate_fundamental_score(
                inputs,
                weight_revenue=settings.weight_revenue,
                weight_margin=settings.weight_margin,
                weight_fcf=settings.weight_fcf,
                weight_eps=settings.weight_eps,
                weight_roic=settings.weight_roic,
                weight_debt=settings.weight_debt,
                weight_cash=settings.weight_cash,
            )
        except Exception:
            logger.exception("Scoring calculation failed for %s", ticker)
            return CompanyProcessingStatus.FAILED

        await ScoreRepository(session).insert_score(company_id, date.today(), result)
        await session.commit()

    if inputs.quarters_available < MIN_QUARTERS_FOR_FULL_CONFIDENCE:
        logger.info(
            "%s scored with limited history (%d quarters available)", ticker, inputs.quarters_available
        )
        return CompanyProcessingStatus.PARTIAL
    return CompanyProcessingStatus.SUCCESS


async def calculate_all_scores(*, settings: Settings | None = None) -> IngestionSummary:
    settings = settings or get_settings()
    summary = IngestionSummary()

    async with AsyncSessionLocal() as session:
        companies = await CompanyRepository(session).list_companies(
            exchange="NYSE", active_only=True, limit=1_000_000, offset=0
        )

    semaphore = asyncio.Semaphore(settings.api_request_concurrency)

    async def _process(company: Company) -> None:
        async with semaphore:
            status = await calculate_company_score(company.id, company.ticker, settings)
            summary.record(status)

    await asyncio.gather(*(_process(c) for c in companies))

    logger.info("Score calculation summary:\n%s", summary.as_report())
    return summary
