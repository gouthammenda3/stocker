"""Shared, ORM-independent data structures for the calculation layer.

Keeping these dataclasses separate from SQLAlchemy models and from FastAPI
schemas lets `app.calculations` be imported and unit tested with zero
dependency on a database, an HTTP framework, or any external API client.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum


class TrendDirection(str, Enum):
    STRONGLY_INCREASING = "STRONGLY_INCREASING"
    INCREASING = "INCREASING"
    STABLE = "STABLE"
    VOLATILE = "VOLATILE"
    DECREASING = "DECREASING"
    STRONGLY_DECREASING = "STRONGLY_DECREASING"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class EPSTransition(str, Enum):
    """Describes the character of an EPS comparison between two periods."""

    NORMAL = "NORMAL"  # both periods positive (or both negative), ordinary % growth applies
    TURNED_PROFITABLE = "TURNED_PROFITABLE"  # prior period negative, current positive
    TURNED_UNPROFITABLE = "TURNED_UNPROFITABLE"  # prior period positive, current negative
    STILL_NEGATIVE = "STILL_NEGATIVE"  # both periods negative
    UNKNOWN = "UNKNOWN"  # insufficient data


class FCFPattern(str, Enum):
    CONSISTENTLY_INCREASING = "CONSISTENTLY_INCREASING"
    VOLATILE = "VOLATILE"
    DECLINING = "DECLINING"
    NEGATIVE = "NEGATIVE"
    STABLE = "STABLE"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


@dataclass(frozen=True, slots=True)
class QuarterlyFinancials:
    """Raw, normalized per-quarter financial figures.

    This is the common currency between data provider clients, the
    persistence layer, and the calculation layer. All monetary fields are
    plain ``float`` for calculation convenience; callers persisting to
    PostgreSQL convert to ``Decimal`` at the repository boundary.

    Quarters must be supplied to calculation functions in ascending
    chronological order (oldest first, newest last).
    """

    fiscal_year: int
    fiscal_quarter: int
    period_end_date: date
    filing_date: date | None

    revenue: float | None = None
    gross_profit: float | None = None
    operating_income: float | None = None
    net_income: float | None = None
    eps_diluted: float | None = None

    operating_cash_flow: float | None = None
    capital_expenditures: float | None = None
    free_cash_flow: float | None = None

    cash_and_equivalents: float | None = None
    total_assets: float | None = None
    total_debt: float | None = None
    shareholders_equity: float | None = None


@dataclass(frozen=True, slots=True)
class EPSGrowthResult:
    growth: float | None
    transition: EPSTransition


@dataclass(frozen=True, slots=True)
class LeverageResult:
    debt_to_equity: float | None
    debt_to_assets: float | None
    negative_equity: bool


@dataclass(frozen=True, slots=True)
class FCFResult:
    free_cash_flow: float | None
    fcf_margin: float | None


@dataclass(frozen=True, slots=True)
class FundamentalInputs:
    """Aggregated, pre-computed metrics for a single company.

    Produced by ``services.fundamental_analysis_service`` from a company's
    quarterly history and consumed by ``calculations.scoring``. Keeping this
    as the boundary means the scoring functions never need to know how many
    quarters were available or how a metric was derived.
    """

    quarters_available: int

    revenue_growth_yoy: float | None
    revenue_growth_trend: TrendDirection

    operating_margin: float | None
    operating_margin_change: float | None
    operating_margin_trend: TrendDirection

    fcf_latest: float | None
    fcf_margin: float | None
    fcf_growth_yoy: float | None
    fcf_pattern: FCFPattern

    eps_growth_yoy: float | None
    eps_transition: EPSTransition
    eps_growth_trend: TrendDirection

    roic: float | None

    leverage: LeverageResult

    cash_and_equivalents: float | None
    total_debt: float | None
    total_assets: float | None


@dataclass(frozen=True, slots=True)
class FundamentalScoreResult:
    """Fully auditable scoring output: every component plus the metrics
    that produced it, so a final score is always explainable without
    re-deriving anything.
    """

    revenue_score: float
    margin_score: float
    free_cash_flow_score: float
    eps_score: float
    roic_score: float
    debt_score: float
    cash_score: float
    fundamental_score: float

    inputs: FundamentalInputs
