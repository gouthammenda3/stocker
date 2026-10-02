"""FinancialQuarter model: raw quarterly fundamental data per company.

Values are preserved as reported (raw) wherever possible. Derived values
(e.g. free_cash_flow) may additionally be persisted for convenience, but the
authoritative calculations always live in app.calculations and are
recomputed from raw values rather than trusted blindly from storage.

Both `period_end_date` and `filing_date` are preserved deliberately: Phase 1
already anticipates future backtesting, where it is critical to know when a
given financial figure actually became public (filing_date) versus which
reporting period it describes (period_end_date). Using period_end_date alone
would introduce look-ahead bias.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import Date, ForeignKey, Integer, Numeric, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.company import Company

NUMERIC = Numeric(20, 4)


class FinancialQuarter(TimestampMixin, Base):
    __tablename__ = "financial_quarters"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    company_id: Mapped[int] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )

    fiscal_year: Mapped[int] = mapped_column(Integer, nullable=False)
    fiscal_quarter: Mapped[int] = mapped_column(Integer, nullable=False)  # 1-4
    period_end_date: Mapped[date] = mapped_column(Date, nullable=False)
    filing_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    # --- Income statement ---
    revenue: Mapped[Decimal | None] = mapped_column(NUMERIC, nullable=True)
    gross_profit: Mapped[Decimal | None] = mapped_column(NUMERIC, nullable=True)
    operating_income: Mapped[Decimal | None] = mapped_column(NUMERIC, nullable=True)
    net_income: Mapped[Decimal | None] = mapped_column(NUMERIC, nullable=True)
    eps_diluted: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)

    # --- Cash flow ---
    operating_cash_flow: Mapped[Decimal | None] = mapped_column(NUMERIC, nullable=True)
    capital_expenditures: Mapped[Decimal | None] = mapped_column(NUMERIC, nullable=True)
    free_cash_flow: Mapped[Decimal | None] = mapped_column(NUMERIC, nullable=True)

    # --- Balance sheet ---
    cash_and_equivalents: Mapped[Decimal | None] = mapped_column(NUMERIC, nullable=True)
    total_assets: Mapped[Decimal | None] = mapped_column(NUMERIC, nullable=True)
    total_debt: Mapped[Decimal | None] = mapped_column(NUMERIC, nullable=True)
    shareholders_equity: Mapped[Decimal | None] = mapped_column(NUMERIC, nullable=True)

    # --- Phase 2: valuation support ---
    #: Depreciation & amortization for the period. Used only to derive
    #: EBITDA (operating_income + D&A) for EV/EBITDA; never estimated when
    #: missing. See app.calculations.valuation.ev_ebitda.
    depreciation_and_amortization: Mapped[Decimal | None] = mapped_column(NUMERIC, nullable=True)

    company: Mapped["Company"] = relationship(back_populates="financial_quarters")

    __table_args__ = (
        UniqueConstraint(
            "company_id", "fiscal_year", "fiscal_quarter", name="uq_company_fiscal_period"
        ),
    )

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<FinancialQuarter company_id={self.company_id} "
            f"FY{self.fiscal_year}Q{self.fiscal_quarter}>"
        )
