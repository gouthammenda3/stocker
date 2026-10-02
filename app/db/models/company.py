"""Company model: the NYSE equity universe."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.financial_quarter import FinancialQuarter
    from app.db.models.fundamental_score import FundamentalScore


class Company(TimestampMixin, Base):
    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    ticker: Mapped[str] = mapped_column(String(16), nullable=False, unique=True, index=True)
    company_name: Mapped[str] = mapped_column(String(256), nullable=False)
    exchange: Mapped[str] = mapped_column(String(32), nullable=False, default="NYSE")
    sector: Mapped[str | None] = mapped_column(String(128), nullable=True)
    industry: Mapped[str | None] = mapped_column(String(128), nullable=True)
    cik: Mapped[str | None] = mapped_column(String(10), nullable=True, index=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    financial_quarters: Mapped[list["FinancialQuarter"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )
    fundamental_scores: Mapped[list["FundamentalScore"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_companies_exchange_active", "exchange", "active"),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Company ticker={self.ticker!r} name={self.company_name!r}>"
