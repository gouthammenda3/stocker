"""Data-access layer for ``MarketPrice`` records.

A single row per (company, price_date) is maintained (upserted) -- unlike
``ValuationSnapshot``, price observations for a given date are an
objective fact that may legitimately be refreshed intraday, so this is not
an insert-only history table. Once a date is in the past, callers should
treat its row as immutable in practice (the provider's daily close will
not change retroactively).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.market_price import MarketPrice


def _to_decimal(value: float | None) -> Decimal | None:
    if value is None:
        return None
    return Decimal(str(value))


class MarketPriceRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_price_on_date(self, company_id: int, price_date: date) -> MarketPrice | None:
        stmt = select(MarketPrice).where(
            MarketPrice.company_id == company_id, MarketPrice.price_date == price_date
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_latest_price_as_of(
        self, company_id: int, as_of_date: date
    ) -> MarketPrice | None:
        """Most recent price with ``price_date <= as_of_date`` -- the
        point-in-time-correct lookup used for historical/backtest
        valuation calculations."""
        stmt = (
            select(MarketPrice)
            .where(MarketPrice.company_id == company_id, MarketPrice.price_date <= as_of_date)
            .order_by(MarketPrice.price_date.desc())
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_prices(
        self, company_id: int, *, start_date: date | None = None, end_date: date | None = None
    ) -> list[MarketPrice]:
        """Ascending price history for a company, optionally bounded."""
        stmt = select(MarketPrice).where(MarketPrice.company_id == company_id)
        if start_date is not None:
            stmt = stmt.where(MarketPrice.price_date >= start_date)
        if end_date is not None:
            stmt = stmt.where(MarketPrice.price_date <= end_date)
        stmt = stmt.order_by(MarketPrice.price_date)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def upsert_price(
        self,
        company_id: int,
        price_date: date,
        *,
        close_price: float,
        shares_outstanding: float | None = None,
        market_cap: float | None = None,
        source: str | None = None,
        split_adjusted: bool | None = None,
    ) -> tuple[MarketPrice, bool]:
        """Insert or update the price observation for a single date.
        Returns (MarketPrice, created)."""
        existing = await self.get_price_on_date(company_id, price_date)
        fields = dict(
            close_price=_to_decimal(close_price),
            shares_outstanding=_to_decimal(shares_outstanding),
            market_cap=_to_decimal(market_cap),
            source=source,
            split_adjusted=split_adjusted,
        )
        if existing is None:
            record = MarketPrice(company_id=company_id, price_date=price_date, **fields)
            self._session.add(record)
            await self._session.flush()
            return record, True

        for key, value in fields.items():
            setattr(existing, key, value)
        await self._session.flush()
        return existing, False
