"""Data-access layer for ``FundamentalScore`` records.

Scores are always inserted as new rows (never updated in place) so that the
full history of a company's score over time is preserved for later
analysis/backtesting.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.calculations.models import FundamentalScoreResult
from app.db.models.fundamental_score import FundamentalScore


class ScoreRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def insert_score(
        self, company_id: int, calculation_date: date, result: FundamentalScoreResult
    ) -> FundamentalScore:
        inputs = result.inputs
        record = FundamentalScore(
            company_id=company_id,
            calculation_date=calculation_date,
            revenue_score=result.revenue_score,
            margin_score=result.margin_score,
            free_cash_flow_score=result.free_cash_flow_score,
            eps_score=result.eps_score,
            roic_score=result.roic_score,
            debt_score=result.debt_score,
            cash_score=result.cash_score,
            fundamental_score=result.fundamental_score,
            revenue_growth_yoy=inputs.revenue_growth_yoy,
            operating_margin=inputs.operating_margin,
            operating_margin_change=inputs.operating_margin_change,
            fcf_growth_yoy=inputs.fcf_growth_yoy,
            eps_growth_yoy=inputs.eps_growth_yoy,
            roic=inputs.roic,
            debt_to_equity=inputs.leverage.debt_to_equity,
        )
        self._session.add(record)
        await self._session.flush()
        return record

    async def get_latest_for_company(self, company_id: int) -> FundamentalScore | None:
        stmt = (
            select(FundamentalScore)
            .where(FundamentalScore.company_id == company_id)
            .order_by(FundamentalScore.calculation_date.desc(), FundamentalScore.id.desc())
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_latest_scores(self, *, min_score: float | None = None) -> list[FundamentalScore]:
        """Return the single most recent ``FundamentalScore`` row per
        company (across all companies), optionally filtered by a minimum
        total score, ordered by score descending.

        Implemented with a self-join on a per-company max-calculation_date
        subquery so it works portably across PostgreSQL (production) and
        SQLite (tests).
        """
        latest_date_per_company = (
            select(
                FundamentalScore.company_id,
                FundamentalScore.calculation_date,
                FundamentalScore.id,
            )
            .order_by(
                FundamentalScore.company_id,
                FundamentalScore.calculation_date.desc(),
                FundamentalScore.id.desc(),
            )
        )
        rows = (await self._session.execute(latest_date_per_company)).all()

        latest_id_by_company: dict[int, int] = {}
        for company_id, _calc_date, score_id in rows:
            if company_id not in latest_id_by_company:
                latest_id_by_company[company_id] = score_id

        if not latest_id_by_company:
            return []

        stmt = select(FundamentalScore).where(
            FundamentalScore.id.in_(latest_id_by_company.values())
        )
        if min_score is not None:
            stmt = stmt.where(FundamentalScore.fundamental_score >= min_score)
        stmt = stmt.order_by(FundamentalScore.fundamental_score.desc())

        result = await self._session.execute(stmt)
        return list(result.scalars().all())
