"""FundamentalScore model: auditable scoring output per company per run.

Every score is stored alongside the component scores *and* the underlying
metrics that produced them, so a score can always be explained without
recomputation (requirement: "a fundamental score must always be explainable
from its component scores").

Historical rows are preserved (never overwritten) so score trends can be
analyzed over time.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import Date, Float, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.company import Company


class FundamentalScore(TimestampMixin, Base):
    __tablename__ = "fundamental_scores"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    company_id: Mapped[int] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    calculation_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)

    # --- Component scores (points earned out of each weight) ---
    revenue_score: Mapped[float] = mapped_column(Float, nullable=False)
    margin_score: Mapped[float] = mapped_column(Float, nullable=False)
    free_cash_flow_score: Mapped[float] = mapped_column(Float, nullable=False)
    eps_score: Mapped[float] = mapped_column(Float, nullable=False)
    roic_score: Mapped[float] = mapped_column(Float, nullable=False)
    debt_score: Mapped[float] = mapped_column(Float, nullable=False)
    cash_score: Mapped[float] = mapped_column(Float, nullable=False)

    # --- Final ---
    fundamental_score: Mapped[float] = mapped_column(Float, nullable=False, index=True)

    # --- Audit metrics used to derive the scores above ---
    revenue_growth_yoy: Mapped[float | None] = mapped_column(Float, nullable=True)
    operating_margin: Mapped[float | None] = mapped_column(Float, nullable=True)
    operating_margin_change: Mapped[float | None] = mapped_column(Float, nullable=True)
    fcf_growth_yoy: Mapped[float | None] = mapped_column(Float, nullable=True)
    eps_growth_yoy: Mapped[float | None] = mapped_column(Float, nullable=True)
    roic: Mapped[float | None] = mapped_column(Float, nullable=True)
    debt_to_equity: Mapped[float | None] = mapped_column(Float, nullable=True)

    company: Mapped["Company"] = relationship(back_populates="fundamental_scores")

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<FundamentalScore company_id={self.company_id} "
            f"date={self.calculation_date} score={self.fundamental_score}>"
        )
