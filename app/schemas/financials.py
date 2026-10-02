"""Pydantic response schemas for raw financials and fundamental scores."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class FinancialQuarterRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    fiscal_year: int
    fiscal_quarter: int
    period_end_date: date
    filing_date: date | None

    revenue: Decimal | None
    gross_profit: Decimal | None
    operating_income: Decimal | None
    net_income: Decimal | None
    eps_diluted: Decimal | None

    operating_cash_flow: Decimal | None
    capital_expenditures: Decimal | None
    free_cash_flow: Decimal | None

    cash_and_equivalents: Decimal | None
    total_assets: Decimal | None
    total_debt: Decimal | None
    shareholders_equity: Decimal | None


class CompanyFinancialsResponse(BaseModel):
    ticker: str
    company_name: str
    quarters: list[FinancialQuarterRead]


class FundamentalScoreRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    calculation_date: date

    revenue_score: float
    margin_score: float
    free_cash_flow_score: float
    eps_score: float
    roic_score: float
    debt_score: float
    cash_score: float
    fundamental_score: float

    revenue_growth_yoy: float | None
    operating_margin: float | None
    operating_margin_change: float | None
    fcf_growth_yoy: float | None
    eps_growth_yoy: float | None
    roic: float | None
    debt_to_equity: float | None


class CompanyFundamentalsResponse(BaseModel):
    ticker: str
    company_name: str
    score: FundamentalScoreRead | None
