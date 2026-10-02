"""Data-access layer for ``Company`` records.

Keeps SQLAlchemy query construction out of services; services depend only
on these repository methods and the ``NormalizedCompany`` DTO.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.base import NormalizedCompany
from app.db.models.company import Company


@dataclass(slots=True)
class UpsertSummary:
    created: int = 0
    updated: int = 0
    unchanged: int = 0


class CompanyRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_ticker(self, ticker: str) -> Company | None:
        result = await self._session.execute(select(Company).where(Company.ticker == ticker))
        return result.scalar_one_or_none()

    async def get_by_id(self, company_id: int) -> Company | None:
        return await self._session.get(Company, company_id)

    async def list_companies(
        self,
        *,
        exchange: str | None = None,
        active_only: bool = True,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Company]:
        stmt = select(Company)
        if exchange:
            stmt = stmt.where(Company.exchange == exchange)
        if active_only:
            stmt = stmt.where(Company.active.is_(True))
        stmt = stmt.order_by(Company.ticker).limit(limit).offset(offset)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def count_companies(self, *, exchange: str | None = None, active_only: bool = True) -> int:
        stmt = select(func.count()).select_from(Company)
        if exchange:
            stmt = stmt.where(Company.exchange == exchange)
        if active_only:
            stmt = stmt.where(Company.active.is_(True))
        result = await self._session.execute(stmt)
        return int(result.scalar_one())

    async def list_all_active_tickers(self, *, exchange: str | None = None) -> list[str]:
        stmt = select(Company.ticker).where(Company.active.is_(True))
        if exchange:
            stmt = stmt.where(Company.exchange == exchange)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def list_all_active(self, *, exchange: str | None = None) -> list[Company]:
        """Return every active ``Company`` (no pagination) -- used by
        Phase 2 peer-group calculation, which needs the full universe to
        group companies by industry/sector."""
        stmt = select(Company).where(Company.active.is_(True))
        if exchange:
            stmt = stmt.where(Company.exchange == exchange)
        stmt = stmt.order_by(Company.ticker)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def update_profile(
        self, company: Company, *, sector: str | None, industry: str | None
    ) -> Company:
        """Enrich a company's sector/industry classification (Phase 2 peer
        selection depends on these being populated; see
        ``app.services.peer_service``). Only overwrites a field when a new
        non-null value is supplied."""
        if sector is not None:
            company.sector = sector
        if industry is not None:
            company.industry = industry
        await self._session.flush()
        return company

    async def upsert(self, normalized: NormalizedCompany) -> tuple[Company, bool]:
        """Insert or update a company by ticker. Returns (Company, created)."""
        existing = await self.get_by_ticker(normalized.ticker)
        if existing is None:
            company = Company(
                ticker=normalized.ticker,
                company_name=normalized.company_name,
                exchange=normalized.exchange,
                sector=normalized.sector,
                industry=normalized.industry,
                cik=normalized.cik,
                active=normalized.active,
            )
            self._session.add(company)
            await self._session.flush()
            return company, True

        existing.company_name = normalized.company_name
        existing.exchange = normalized.exchange
        existing.sector = normalized.sector or existing.sector
        existing.industry = normalized.industry or existing.industry
        existing.cik = normalized.cik or existing.cik
        existing.active = normalized.active
        await self._session.flush()
        return existing, False

    async def mark_inactive_except(self, tickers_to_keep: set[str], *, exchange: str) -> int:
        """Mark companies no longer present in the latest universe sync as
        inactive (soft delete), preserving their historical data."""
        stmt = select(Company).where(Company.exchange == exchange, Company.active.is_(True))
        result = await self._session.execute(stmt)
        count = 0
        for company in result.scalars().all():
            if company.ticker not in tickers_to_keep:
                company.active = False
                count += 1
        if count:
            await self._session.flush()
        return count
