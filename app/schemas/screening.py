"""Screening request/response schemas.

``FundamentalScreenCriteria`` centralizes every tunable screening
parameter so none of them are hardcoded in routes/services; it doubles as
the FastAPI query-parameter model and the input to
``app.services.screening_service.run_screen``.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class FundamentalScreenCriteria(BaseModel):
    min_score: float = Field(0.0, ge=0, le=100, description="Minimum fundamental score (0-100).")
    min_revenue_growth: float | None = Field(
        None, description="Minimum YoY revenue growth (e.g. 0.05 for 5%)."
    )
    require_positive_fcf: bool = Field(False, description="Require latest-quarter FCF > 0.")
    max_debt_to_equity: float | None = Field(None, description="Maximum Debt/Equity ratio.")
    min_roic: float | None = Field(None, description="Minimum Return on Invested Capital.")
    minimum_quarters: int = Field(
        1, ge=1, description="Minimum quarters of financial history required."
    )
    limit: int = Field(50, ge=1, le=500)
    offset: int = Field(0, ge=0)


class ScreeningResultItem(BaseModel):
    ticker: str
    company_name: str
    fundamental_score: float
    revenue_growth_yoy: float | None
    fcf_growth_yoy: float | None
    operating_margin: float | None
    roic: float | None
    debt_to_equity: float | None
    component_scores: dict[str, float]


class ScreeningResponse(BaseModel):
    items: list[ScreeningResultItem]
    total: int
    criteria: FundamentalScreenCriteria
