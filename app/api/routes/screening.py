"""``/screening/fundamentals`` endpoint: ranked, criteria-based screening."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.schemas.screening import FundamentalScreenCriteria, ScreeningResponse
from app.services.screening_service import run_screen

router = APIRouter(prefix="/screening", tags=["screening"])


@router.get("/fundamentals", response_model=ScreeningResponse)
async def screen_fundamentals(
    min_score: float = Query(0.0, ge=0, le=100),
    min_revenue_growth: float | None = Query(None),
    require_positive_fcf: bool = Query(False),
    max_debt_to_equity: float | None = Query(None),
    min_roic: float | None = Query(None),
    minimum_quarters: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> ScreeningResponse:
    criteria = FundamentalScreenCriteria(
        min_score=min_score,
        min_revenue_growth=min_revenue_growth,
        require_positive_fcf=require_positive_fcf,
        max_debt_to_equity=max_debt_to_equity,
        min_roic=min_roic,
        minimum_quarters=minimum_quarters,
        limit=limit,
        offset=offset,
    )
    items, total = await run_screen(session, criteria)
    return ScreeningResponse(items=items, total=total, criteria=criteria)
