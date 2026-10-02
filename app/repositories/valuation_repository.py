"""Data-access layer for ``ValuationSnapshot`` records.

Snapshots are always inserted as new rows and never updated in place
(spec: "Do not overwrite historical valuation snapshots"), mirroring the
Phase 1 ``ScoreRepository`` pattern so that every valuation run is
preserved for backtesting and trend analysis.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.calculations.models import ValuationSnapshotInput
from app.db.models.valuation_snapshot import CALCULATION_VERSION, ValuationSnapshot


def _to_decimal(value: float | None) -> Decimal | None:
    if value is None:
        return None
    return Decimal(str(value))


class ValuationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def insert_snapshot(
        self, company_id: int, data: ValuationSnapshotInput
    ) -> ValuationSnapshot:
        inputs = data.score.inputs
        fv = inputs.fair_value
        mos = inputs.margin_of_safety
        dcf = data.dcf

        fair_value_methods_detail = [
            dict(
                method=m.method,
                value=m.value,
                weight=m.weight,
                is_valid=m.is_valid,
                reason=m.reason,
            )
            for m in fv.methods
        ]
        dcf_scenarios_detail = [
            dict(
                name=s.name,
                growth_rate=s.growth_rate,
                discount_rate=s.discount_rate,
                terminal_growth_rate=s.terminal_growth_rate,
                value_per_share=s.value_per_share,
            )
            for s in dcf.scenarios
        ]

        record = ValuationSnapshot(
            company_id=company_id,
            valuation_date=data.valuation_date,
            market_price=_to_decimal(inputs.market_price),
            market_cap=_to_decimal(inputs.market_cap),
            enterprise_value=_to_decimal(inputs.enterprise_value),
            pe_ratio=_to_decimal(inputs.pe_ratio.value),
            pe_ratio_reason=inputs.pe_ratio.reason,
            forward_pe_ratio=_to_decimal(inputs.forward_pe_ratio.value),
            forward_pe_ratio_reason=inputs.forward_pe_ratio.reason,
            peg_ratio=_to_decimal(inputs.peg_ratio.value),
            peg_ratio_reason=inputs.peg_ratio.reason,
            price_to_fcf=_to_decimal(inputs.price_to_fcf.value),
            price_to_fcf_reason=inputs.price_to_fcf.reason,
            ev_to_ebitda=_to_decimal(inputs.ev_to_ebitda.value),
            ev_to_ebitda_reason=inputs.ev_to_ebitda.reason,
            earnings_yield=_to_decimal(inputs.earnings_yield.value),
            earnings_yield_reason=inputs.earnings_yield.reason,
            fcf_yield=_to_decimal(inputs.fcf_yield.value),
            fcf_yield_reason=inputs.fcf_yield.reason,
            pe_historical_percentile=inputs.pe_historical_percentile,
            price_to_fcf_historical_percentile=inputs.price_to_fcf_historical_percentile,
            ev_ebitda_historical_percentile=inputs.ev_ebitda_historical_percentile,
            historical_sample_size=inputs.historical_sample_size,
            sector_median_pe=_to_decimal(data.sector_median_pe),
            industry_median_pe=_to_decimal(data.industry_median_pe),
            sector_median_price_to_fcf=_to_decimal(data.sector_median_price_to_fcf),
            industry_median_price_to_fcf=_to_decimal(data.industry_median_price_to_fcf),
            sector_median_ev_ebitda=_to_decimal(data.sector_median_ev_ebitda),
            industry_median_ev_ebitda=_to_decimal(data.industry_median_ev_ebitda),
            sector_peer_sample_size=data.sector_peer_sample_size,
            industry_peer_sample_size=data.industry_peer_sample_size,
            estimated_fair_value_low=_to_decimal(fv.low),
            estimated_fair_value_base=_to_decimal(fv.base),
            estimated_fair_value_high=_to_decimal(fv.high),
            margin_of_safety_low=mos.margin_of_safety_low if mos else None,
            margin_of_safety_base=mos.margin_of_safety_base if mos else None,
            margin_of_safety_high=mos.margin_of_safety_high if mos else None,
            fair_value_methods_detail=fair_value_methods_detail,
            dcf_value_per_share=_to_decimal(dcf.value_per_share),
            dcf_confidence=dcf.confidence.value,
            dcf_unavailable_reason=dcf.unavailable_reason,
            dcf_scenarios_detail=dcf_scenarios_detail,
            historical_valuation_score=data.score.historical_valuation_score,
            peer_valuation_score=data.score.peer_valuation_score,
            cashflow_valuation_score=data.score.cashflow_valuation_score,
            earnings_valuation_score=data.score.earnings_valuation_score,
            intrinsic_value_score=data.score.intrinsic_value_score,
            valuation_score=data.score.valuation_score,
            valuation_methodology_type=inputs.methodology.value,
            data_quality=inputs.data_quality.value,
            valuation_confidence_score=inputs.valuation_confidence_score,
            calculation_version=CALCULATION_VERSION,
        )
        self._session.add(record)
        await self._session.flush()
        return record

    async def get_latest_for_company(self, company_id: int) -> ValuationSnapshot | None:
        stmt = (
            select(ValuationSnapshot)
            .where(ValuationSnapshot.company_id == company_id)
            .order_by(ValuationSnapshot.valuation_date.desc(), ValuationSnapshot.id.desc())
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_latest_as_of(
        self, company_id: int, as_of_date: date
    ) -> ValuationSnapshot | None:
        """Most recent snapshot with ``valuation_date <= as_of_date`` --
        used for backtesting lookups."""
        stmt = (
            select(ValuationSnapshot)
            .where(
                ValuationSnapshot.company_id == company_id,
                ValuationSnapshot.valuation_date <= as_of_date,
            )
            .order_by(ValuationSnapshot.valuation_date.desc(), ValuationSnapshot.id.desc())
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_snapshots_for_company(
        self, company_id: int, *, limit: int = 50, offset: int = 0
    ) -> list[ValuationSnapshot]:
        """Descending (newest -> oldest) snapshot history for a company."""
        stmt = (
            select(ValuationSnapshot)
            .where(ValuationSnapshot.company_id == company_id)
            .order_by(ValuationSnapshot.valuation_date.desc(), ValuationSnapshot.id.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def list_historical_metric_values(
        self,
        company_id: int,
        metric: str,
        *,
        as_of_date: date,
        window_years: int,
    ) -> list[float]:
        """Return non-null historical values of ``metric`` (one of
        "pe_ratio", "price_to_fcf", "ev_to_ebitda") for a company, limited
        to snapshots dated within ``[as_of_date - window_years, as_of_date]``.

        Used as the input series for
        ``app.calculations.valuation.historical_percentile``. Only columns
        on ``ValuationSnapshot`` may be requested; an unknown metric name
        raises ``ValueError`` rather than silently returning nothing.
        """
        column = getattr(ValuationSnapshot, metric, None)
        if column is None or metric not in {"pe_ratio", "price_to_fcf", "ev_to_ebitda"}:
            raise ValueError(f"Unsupported historical metric: {metric!r}")

        start_date = as_of_date.replace(year=as_of_date.year - window_years)
        stmt = (
            select(column)
            .where(
                ValuationSnapshot.company_id == company_id,
                ValuationSnapshot.valuation_date <= as_of_date,
                ValuationSnapshot.valuation_date >= start_date,
                column.is_not(None),
            )
            .order_by(ValuationSnapshot.valuation_date)
        )
        result = await self._session.execute(stmt)
        return [float(v) for v in result.scalars().all()]

    async def list_latest_snapshots(
        self, *, min_score: float | None = None
    ) -> list[ValuationSnapshot]:
        """Return the single most recent ``ValuationSnapshot`` row per
        company, optionally filtered by a minimum ``valuation_score``,
        ordered by score descending. Mirrors
        ``ScoreRepository.list_latest_scores``."""
        latest_per_company = select(
            ValuationSnapshot.company_id,
            ValuationSnapshot.valuation_date,
            ValuationSnapshot.id,
        ).order_by(
            ValuationSnapshot.company_id,
            ValuationSnapshot.valuation_date.desc(),
            ValuationSnapshot.id.desc(),
        )
        rows = (await self._session.execute(latest_per_company)).all()

        latest_id_by_company: dict[int, int] = {}
        for company_id, _valuation_date, snapshot_id in rows:
            if company_id not in latest_id_by_company:
                latest_id_by_company[company_id] = snapshot_id

        if not latest_id_by_company:
            return []

        stmt = select(ValuationSnapshot).where(
            ValuationSnapshot.id.in_(latest_id_by_company.values())
        )
        if min_score is not None:
            stmt = stmt.where(ValuationSnapshot.valuation_score >= min_score)
        stmt = stmt.order_by(ValuationSnapshot.valuation_score.desc())

        result = await self._session.execute(stmt)
        return list(result.scalars().all())
