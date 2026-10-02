"""``/companies`` endpoints: list and retrieve the NYSE equity universe."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.repositories.company_repository import CompanyRepository
from app.schemas.company import CompanyListResponse, CompanyRead

router = APIRouter(prefix="/companies", tags=["companies"])


@router.get("", response_model=CompanyListResponse)
async def list_companies(
    exchange: str | None = Query(None, description="Filter by exchange, e.g. NYSE."),
    active_only: bool = Query(True),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> CompanyListResponse:
    repo = CompanyRepository(session)
    companies = await repo.list_companies(
        exchange=exchange, active_only=active_only, limit=limit, offset=offset
    )
    total = await repo.count_companies(exchange=exchange, active_only=active_only)
    return CompanyListResponse(
        items=[CompanyRead.model_validate(c) for c in companies],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{ticker}", response_model=CompanyRead)
async def get_company(ticker: str, session: AsyncSession = Depends(get_session)) -> CompanyRead:
    repo = CompanyRepository(session)
    company = await repo.get_by_ticker(ticker.upper())
    if company is None:
        raise HTTPException(status_code=404, detail=f"Company '{ticker}' not found")
    return CompanyRead.model_validate(company)
