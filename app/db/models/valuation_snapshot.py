"""ValuationSnapshot model: auditable, insert-only valuation history per
company per calculation run.

Mirrors the ``FundamentalScore`` insert-only pattern: rows are never
updated in place, so historical valuations are preserved for backtesting
and trend analysis (spec: "Do not overwrite historical valuation
snapshots"). Every score is stored alongside the metrics, peer medians,
and fair-value methods that produced it, so nothing needs to be
recalculated just to explain a past result.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import JSON, Date, Float, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.company import Company

PRICE = Numeric(14, 4)
MULTIPLE = Numeric(14, 4)
YIELD = Numeric(10, 6)
MONEY = Numeric(22, 4)

#: Bump whenever the deterministic valuation methodology changes in a way
#: that would make old and new snapshots not directly comparable.
CALCULATION_VERSION = "1.0.0"


class ValuationSnapshot(TimestampMixin, Base):
    __tablename__ = "valuation_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    company_id: Mapped[int] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    valuation_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)

    # --- Market context ---
    market_price: Mapped[Decimal | None] = mapped_column(PRICE, nullable=True)
    market_cap: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    enterprise_value: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)

    # --- Valuation metrics (null + machine-readable reason when invalid) ---
    pe_ratio: Mapped[Decimal | None] = mapped_column(MULTIPLE, nullable=True)
    pe_ratio_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    forward_pe_ratio: Mapped[Decimal | None] = mapped_column(MULTIPLE, nullable=True)
    forward_pe_ratio_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    peg_ratio: Mapped[Decimal | None] = mapped_column(MULTIPLE, nullable=True)
    peg_ratio_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    price_to_fcf: Mapped[Decimal | None] = mapped_column(MULTIPLE, nullable=True)
    price_to_fcf_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ev_to_ebitda: Mapped[Decimal | None] = mapped_column(MULTIPLE, nullable=True)
    ev_to_ebitda_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    earnings_yield: Mapped[Decimal | None] = mapped_column(YIELD, nullable=True)
    earnings_yield_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    fcf_yield: Mapped[Decimal | None] = mapped_column(YIELD, nullable=True)
    fcf_yield_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # --- Historical valuation analysis ---
    pe_historical_percentile: Mapped[float | None] = mapped_column(Float, nullable=True)
    price_to_fcf_historical_percentile: Mapped[float | None] = mapped_column(Float, nullable=True)
    ev_ebitda_historical_percentile: Mapped[float | None] = mapped_column(Float, nullable=True)
    historical_sample_size: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # --- Peer-relative metrics ---
    sector_median_pe: Mapped[Decimal | None] = mapped_column(MULTIPLE, nullable=True)
    industry_median_pe: Mapped[Decimal | None] = mapped_column(MULTIPLE, nullable=True)
    sector_median_price_to_fcf: Mapped[Decimal | None] = mapped_column(MULTIPLE, nullable=True)
    industry_median_price_to_fcf: Mapped[Decimal | None] = mapped_column(MULTIPLE, nullable=True)
    sector_median_ev_ebitda: Mapped[Decimal | None] = mapped_column(MULTIPLE, nullable=True)
    industry_median_ev_ebitda: Mapped[Decimal | None] = mapped_column(MULTIPLE, nullable=True)
    sector_peer_sample_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    industry_peer_sample_size: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # --- Valuation estimates (fair value range + margin of safety) ---
    estimated_fair_value_low: Mapped[Decimal | None] = mapped_column(PRICE, nullable=True)
    estimated_fair_value_base: Mapped[Decimal | None] = mapped_column(PRICE, nullable=True)
    estimated_fair_value_high: Mapped[Decimal | None] = mapped_column(PRICE, nullable=True)
    margin_of_safety_low: Mapped[float | None] = mapped_column(Float, nullable=True)
    margin_of_safety_base: Mapped[float | None] = mapped_column(Float, nullable=True)
    margin_of_safety_high: Mapped[float | None] = mapped_column(Float, nullable=True)
    #: Per-method fair-value detail: [{method, value, weight, is_valid, reason}, ...]
    fair_value_methods_detail: Mapped[list | None] = mapped_column(JSON, nullable=True)

    # --- DCF detail (one of the fair-value methods, broken out for audit) ---
    dcf_value_per_share: Mapped[Decimal | None] = mapped_column(PRICE, nullable=True)
    dcf_confidence: Mapped[str | None] = mapped_column(String(16), nullable=True)
    dcf_unavailable_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    #: [{name, growth_rate, discount_rate, terminal_growth_rate, value_per_share}, ...]
    dcf_scenarios_detail: Mapped[list | None] = mapped_column(JSON, nullable=True)

    # --- Scores ---
    historical_valuation_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    peer_valuation_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    cashflow_valuation_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    earnings_valuation_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    intrinsic_value_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    valuation_score: Mapped[float | None] = mapped_column(Float, nullable=True, index=True)

    # --- Classification / data quality ---
    valuation_methodology_type: Mapped[str] = mapped_column(
        String(16), nullable=False, default="STANDARD"
    )
    data_quality: Mapped[str] = mapped_column(String(16), nullable=False, default="INSUFFICIENT")
    valuation_confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)

    # --- Audit ---
    calculation_version: Mapped[str] = mapped_column(
        String(16), nullable=False, default=CALCULATION_VERSION
    )

    company: Mapped["Company"] = relationship(back_populates="valuation_snapshots")

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<ValuationSnapshot company_id={self.company_id} "
            f"date={self.valuation_date} score={self.valuation_score}>"
        )
