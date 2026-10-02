"""Applies configurable fundamental-screening criteria against each
company's latest score and persisted financial history, returning a
ranked (score descending) list of matching companies with full component
scores for auditability.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.company_repository import CompanyRepository
from app.repositories.financial_repository import FinancialRepository
from app.repositories.score_repository import ScoreRepository
from app.schemas.screening import FundamentalScreenCriteria, ScreeningResultItem


async def run_screen(
    session: AsyncSession, criteria: FundamentalScreenCriteria
) -> tuple[list[ScreeningResultItem], int]:
    """Returns (page_of_results, total_matching_count)."""
    score_repo = ScoreRepository(session)
    company_repo = CompanyRepository(session)
    financial_repo = FinancialRepository(session)

    latest_scores = await score_repo.list_latest_scores(min_score=criteria.min_score)

    results: list[ScreeningResultItem] = []
    for score in latest_scores:
        if criteria.min_revenue_growth is not None and (
            score.revenue_growth_yoy is None or score.revenue_growth_yoy < criteria.min_revenue_growth
        ):
            continue
        if criteria.max_debt_to_equity is not None and (
            score.debt_to_equity is None or score.debt_to_equity > criteria.max_debt_to_equity
        ):
            continue
        if criteria.min_roic is not None and (score.roic is None or score.roic < criteria.min_roic):
            continue

        company = await company_repo.get_by_id(score.company_id)
        if company is None or not company.active:
            continue

        if criteria.minimum_quarters > 1:
            quarter_count = await financial_repo.count_quarters(company.id)
            if quarter_count < criteria.minimum_quarters:
                continue

        if criteria.require_positive_fcf:
            quarters = await financial_repo.list_quarters(company.id)
            if not quarters or quarters[-1].free_cash_flow is None or quarters[-1].free_cash_flow <= 0:
                continue

        results.append(
            ScreeningResultItem(
                ticker=company.ticker,
                company_name=company.company_name,
                fundamental_score=score.fundamental_score,
                revenue_growth_yoy=score.revenue_growth_yoy,
                fcf_growth_yoy=score.fcf_growth_yoy,
                operating_margin=score.operating_margin,
                roic=score.roic,
                debt_to_equity=score.debt_to_equity,
                component_scores={
                    "revenue": score.revenue_score,
                    "margin": score.margin_score,
                    "free_cash_flow": score.free_cash_flow_score,
                    "eps": score.eps_score,
                    "roic": score.roic_score,
                    "debt": score.debt_score,
                    "cash": score.cash_score,
                },
            )
        )

    total = len(results)
    page = results[criteria.offset : criteria.offset + criteria.limit]
    return page, total
