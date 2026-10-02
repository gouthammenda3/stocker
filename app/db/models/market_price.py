"""MarketPrice model: historical price/shares-outstanding/market-cap
observations per company per date.

Phase 1 stores no price data at all; this table is the foundation for (a)
building a historical series of valuation metrics over time (used by
``app.calculations.valuation.historical_percentile``) and (b)
``as_of_date`` backtesting, by always selecting the most recent row with
``price_date <= as_of_date``.

``shares_outstanding`` is sourced from SEC filings (point-in-time correct
for the given ``price_date``, not today's current count), while
``close_price`` comes from the configured ``PriceDataProvider``.
``split_adjusted`` documents whether the provider's price series has been
adjusted for stock splits (see ``app.clients.price_data_client`` for the
provider-specific adjustment policy).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Date, ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.company import Company


class MarketPrice(TimestampMixin, Base):
    __tablename__ = "market_prices"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    company_id: Mapped[int] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )

    price_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    close_price: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    shares_outstanding: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), nullable=True)
    market_cap: Mapped[Decimal | None] = mapped_column(Numeric(22, 4), nullable=True)

    #: Data provider identifier (e.g. "stooq"), for auditability.
    source: Mapped[str | None] = mapped_column(String(32), nullable=True)
    #: Whether close_price is split-adjusted, per the provider's documented
    #: policy -- never assumed.
    split_adjusted: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    company: Mapped["Company"] = relationship(back_populates="market_prices")

    __table_args__ = (
        UniqueConstraint("company_id", "price_date", name="uq_company_price_date"),
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<MarketPrice company_id={self.company_id} date={self.price_date} close={self.close_price}>"
