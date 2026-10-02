"""Data-access layer for ``FinancialQuarter`` records.

Historical quarters are never deleted/truncated on resync; a given
(company, fiscal_year, fiscal_quarter) is upserted in place (e.g. to apply
a restatement), but all other quarters are preserved untouched.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.calculations.models import QuarterlyFinancials
from app.db.models.financial_quarter import FinancialQuarter


def _to_decimal(value: float | None) -> Decimal | None:
    if value is None:
        return None
    return Decimal(str(value))


class FinancialRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_quarters(self, company_id: int) -> list[FinancialQuarter]:
        """Ascending (oldest -> newest) quarters for a company."""
        stmt = (
            select(FinancialQuarter)
            .where(FinancialQuarter.company_id == company_id)
            .order_by(FinancialQuarter.fiscal_year, FinancialQuarter.fiscal_quarter)
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def list_quarters_as_of(
        self, company_id: int, as_of_date: date
    ) -> list[FinancialQuarter]:
        """Ascending quarters known to exist as of ``as_of_date``.

        Critical for backtesting without look-ahead bias: only quarters
        whose ``filing_date`` is on or before ``as_of_date`` are returned.
        A quarter with no recorded ``filing_date`` is conservatively
        excluded whenever an explicit ``as_of_date`` filter is requested,
        since its availability on that date cannot be confirmed.
        """
        stmt = (
            select(FinancialQuarter)
            .where(
                FinancialQuarter.company_id == company_id,
                FinancialQuarter.filing_date.is_not(None),
                FinancialQuarter.filing_date <= as_of_date,
            )
            .order_by(FinancialQuarter.fiscal_year, FinancialQuarter.fiscal_quarter)
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def count_quarters(self, company_id: int) -> int:
        stmt = (
            select(func.count())
            .select_from(FinancialQuarter)
            .where(FinancialQuarter.company_id == company_id)
        )
        result = await self._session.execute(stmt)
        return int(result.scalar_one())

    async def get_quarter(
        self, company_id: int, fiscal_year: int, fiscal_quarter: int
    ) -> FinancialQuarter | None:
        stmt = select(FinancialQuarter).where(
            FinancialQuarter.company_id == company_id,
            FinancialQuarter.fiscal_year == fiscal_year,
            FinancialQuarter.fiscal_quarter == fiscal_quarter,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def upsert_quarter(
        self, company_id: int, quarter: QuarterlyFinancials, free_cash_flow: float | None = None
    ) -> tuple[FinancialQuarter, bool]:
        """Insert or update a single quarter's raw figures. Returns
        (FinancialQuarter, created)."""
        existing = await self.get_quarter(company_id, quarter.fiscal_year, quarter.fiscal_quarter)

        fields = dict(
            period_end_date=quarter.period_end_date,
            filing_date=quarter.filing_date,
            revenue=_to_decimal(quarter.revenue),
            gross_profit=_to_decimal(quarter.gross_profit),
            operating_income=_to_decimal(quarter.operating_income),
            net_income=_to_decimal(quarter.net_income),
            eps_diluted=_to_decimal(quarter.eps_diluted),
            operating_cash_flow=_to_decimal(quarter.operating_cash_flow),
            capital_expenditures=_to_decimal(quarter.capital_expenditures),
            free_cash_flow=_to_decimal(free_cash_flow),
            cash_and_equivalents=_to_decimal(quarter.cash_and_equivalents),
            total_assets=_to_decimal(quarter.total_assets),
            total_debt=_to_decimal(quarter.total_debt),
            shareholders_equity=_to_decimal(quarter.shareholders_equity),
            depreciation_and_amortization=_to_decimal(quarter.depreciation_and_amortization),
        )

        if existing is None:
            record = FinancialQuarter(
                company_id=company_id,
                fiscal_year=quarter.fiscal_year,
                fiscal_quarter=quarter.fiscal_quarter,
                **fields,
            )
            self._session.add(record)
            await self._session.flush()
            return record, True

        for key, value in fields.items():
            setattr(existing, key, value)
        await self._session.flush()
        return existing, False
