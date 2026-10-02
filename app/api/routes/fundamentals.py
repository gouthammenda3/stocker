"""``/companies/{ticker}/financials`` and ``/companies/{ticker}/fundamentals``
endpoints: raw quarterly data and the latest auditable fundamental score.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.repositories.company_repository import CompanyRepository
from app.repositories.financial_repository import FinancialRepository
from app.repositories.score_repository import ScoreRepository
from app.schemas.financials import (
    CompanyFinancialsResponse,
    CompanyFundamentalsResponse,
    FinancialQuarterRead,
    FundamentalScoreRead,
)

router = APIRouter(prefix="/companies", tags=["fundamentals"])


async def _get_company_or_404(ticker: str, session: AsyncSession):
    company = await CompanyRepository(session).get_by_ticker(ticker.upper())
    if company is None:
        raise HTTPException(status_code=404, detail=f"Company '{ticker}' not found")
    return company


@router.get("/{ticker}/financials", response_model=CompanyFinancialsResponse)
async def get_company_financials(
    ticker: str, session: AsyncSession = Depends(get_session)
) -> CompanyFinancialsResponse:
    company = await _get_company_or_404(ticker, session)
    quarters = await FinancialRepository(session).list_quarters(company.id)
    return CompanyFinancialsResponse(
        ticker=company.ticker,
        company_name=company.company_name,
        quarters=[FinancialQuarterRead.model_validate(q) for q in quarters],
    )


@router.get("/{ticker}/fundamentals", response_model=CompanyFundamentalsResponse)
async def get_company_fundamentals(
    ticker: str, session: AsyncSession = Depends(get_session)
) -> CompanyFundamentalsResponse:
    company = await _get_company_or_404(ticker, session)
    score = await ScoreRepository(session).get_latest_for_company(company.id)
    return CompanyFundamentalsResponse(
        ticker=company.ticker,
        company_name=company.company_name,
        score=FundamentalScoreRead.model_validate(score) if score else None,
    )
