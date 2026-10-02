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

    #: Depreciation & amortization for the period. Optional because not
    #: every filer tags it distinctly; used only to derive EBITDA
    #: (``operating_income + D&A``). Phase 2 never estimates a missing
    #: value from unreliable assumptions (e.g. a flat % of revenue) -- see
    #: ``app.calculations.valuation.ev_ebitda``.
    depreciation_and_amortization: float | None = None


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


# ---------------------------------------------------------------------------
# Phase 2: valuation calculation DTOs
# ---------------------------------------------------------------------------


class DataQuality(str, Enum):
    """Confidence tier for a valuation result based on input completeness.

    See ``app.calculations.valuation.data_quality`` for the rules used to
    derive this from market-price availability, historical sample depth,
    peer-group size, and cash-flow stability.
    """

    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INSUFFICIENT = "INSUFFICIENT"


class ValuationMethodologyType(str, Enum):
    """Flags companies whose industry makes standard multiples unreliable.

    Phase 2 fully implements STANDARD only. Other values are recorded for
    transparency/auditability and for later phases to act on; see
    ``app.calculations.valuation.methodology``.
    """

    STANDARD = "STANDARD"
    BANK = "BANK"
    REIT = "REIT"
    INSURANCE = "INSURANCE"
    EARLY_STAGE = "EARLY_STAGE"
    SPECIAL_CASE = "SPECIAL_CASE"


@dataclass(frozen=True, slots=True)
class ValuationMetricResult:
    """A single valuation metric with an explicit null-reason.

    Mirrors the spec's ``{"pe_ratio": null, "reason": "negative_ttm_earnings"}``
    pattern so that every metric is either a usable number or a documented,
    machine-readable reason it could not be calculated. Never both.
    """

    value: float | None
    reason: str | None = None

    def __post_init__(self) -> None:
        if self.value is not None and self.reason is not None:
            raise ValueError("A ValuationMetricResult cannot have both a value and a reason.")

    @property
    def is_valid(self) -> bool:
        return self.value is not None


@dataclass(frozen=True, slots=True)
class ForwardEpsEstimate:
    """An analyst consensus forward-EPS estimate, with provenance.

    ``estimate_date`` is the date the estimate was known to exist. Callers
    performing ``as_of_date`` backtests must reject (treat as unavailable)
    any estimate whose ``estimate_date`` is after the evaluation date -- see
    ``app.calculations.valuation.forward_pe.calculate_forward_pe``.
    """

    eps_estimate: float
    estimate_date: date
    source: str | None = None


@dataclass(frozen=True, slots=True)
class HistoricalDistributionSummary:
    """Percentile summary of a historical metric series."""

    sample_size: int
    p10: float | None
    p25: float | None
    median: float | None
    p75: float | None
    p90: float | None


@dataclass(frozen=True, slots=True)
class PeerComparisonResult:
    """Company value vs. peer-group median for one metric."""

    company_value: float | None
    peer_median: float | None
    peer_sample_size: int
    relative_discount: float | None  # (company_value / peer_median) - 1
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class DCFParameters:
    """Explicit, documented DCF assumptions. Never bury these in code.

    Defaults represent one reasonable, conservative starting point -- not a
    universal truth. Callers are encouraged to supply their own.
    """

    initial_growth_rate: float = 0.06
    growth_years: int = 5
    terminal_growth_rate: float = 0.025
    discount_rate: float = 0.09
    margin_of_safety: float = 0.0

    def validate(self) -> list[str]:
        """Return a list of guardrail violations (empty list == valid)."""

        errors: list[str] = []
        if self.discount_rate <= self.terminal_growth_rate:
            errors.append("discount_rate must exceed terminal_growth_rate")
        if not (-0.5 <= self.terminal_growth_rate <= 0.06):
            errors.append("terminal_growth_rate out of reasonable bounds [-0.5, 0.06]")
        if not (-0.5 <= self.initial_growth_rate <= 1.0):
            errors.append("initial_growth_rate out of reasonable bounds [-0.5, 1.0]")
        if not (1 <= self.growth_years <= 15):
            errors.append("growth_years out of reasonable bounds [1, 15]")
        if not (0.0 <= self.discount_rate <= 0.5):
            errors.append("discount_rate out of reasonable bounds [0.0, 0.5]")
        if not (0.0 <= self.margin_of_safety < 1.0):
            errors.append("margin_of_safety out of reasonable bounds [0.0, 1.0)")
        return errors


@dataclass(frozen=True, slots=True)
class DCFScenario:
    name: str  # "bear", "base", "bull"
    growth_rate: float
    discount_rate: float
    terminal_growth_rate: float
    value_per_share: float


@dataclass(frozen=True, slots=True)
class DCFResult:
    value_per_share: float | None
    confidence: DataQuality
    scenarios: tuple[DCFScenario, ...]
    unavailable_reason: str | None = None


@dataclass(frozen=True, slots=True)
class FairValueMethodResult:
    """One contributing method to the composite fair-value estimate."""

    method: str
    value: float | None
    weight: float
    is_valid: bool
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class FairValueEstimate:
    low: float | None
    base: float | None
    high: float | None
    methods: tuple[FairValueMethodResult, ...]


@dataclass(frozen=True, slots=True)
class MarginOfSafetyResult:
    market_price: float
    fair_value_low: float | None
    fair_value_base: float | None
    fair_value_high: float | None
    margin_of_safety_low: float | None
    margin_of_safety_base: float | None
    margin_of_safety_high: float | None


@dataclass(frozen=True, slots=True)
class ValuationInputs:
    """Aggregated, pre-computed valuation inputs for a single company as of
    a single evaluation date. Produced by ``services.valuation_service`` and
    consumed by ``calculations.valuation.scoring``.
    """

    as_of_date: date
    methodology: ValuationMethodologyType

    market_price: float | None
    market_cap: float | None
    enterprise_value: float | None

    pe_ratio: ValuationMetricResult
    forward_pe_ratio: ValuationMetricResult
    peg_ratio: ValuationMetricResult
    price_to_fcf: ValuationMetricResult
    ev_to_ebitda: ValuationMetricResult
    earnings_yield: ValuationMetricResult
    fcf_yield: ValuationMetricResult

    pe_historical_percentile: float | None
    price_to_fcf_historical_percentile: float | None
    ev_ebitda_historical_percentile: float | None
    historical_sample_size: int

    pe_peer: PeerComparisonResult
    price_to_fcf_peer: PeerComparisonResult
    ev_ebitda_peer: PeerComparisonResult

    fair_value: FairValueEstimate
    margin_of_safety: MarginOfSafetyResult | None

    data_quality: DataQuality
    valuation_confidence_score: float


@dataclass(frozen=True, slots=True)
class ValuationScoreResult:
    """Fully auditable valuation scoring output."""

    historical_valuation_score: float
    peer_valuation_score: float
    cashflow_valuation_score: float
    earnings_valuation_score: float
    intrinsic_value_score: float
    valuation_score: float

    inputs: ValuationInputs


@dataclass(frozen=True, slots=True)
class ValuationSnapshotInput:
    """Hand-off contract between ``valuation_scoring_service`` and
    ``ValuationRepository.insert_snapshot``.

    ``ValuationScoreResult.inputs`` already carries the single
    "preferred" (industry-first, sector-fallback) peer comparison used for
    *scoring*. The ``valuation_snapshots`` table additionally persists the
    raw sector- and industry-level medians independently (spec: "Store
    enough information to reproduce and explain every score"), which this
    DTO supplies on top of the score result.

    ``sector_peer_sample_size``/``industry_peer_sample_size`` are the size
    of the candidate peer *group* (``CompanyPeer`` rows of that
    relationship type with usable data), not a per-metric filtered count --
    each of the three peer metrics may drop a different number of outliers
    from that same group.
    """

    valuation_date: date
    score: ValuationScoreResult
    dcf: DCFResult

    sector_median_pe: float | None
    industry_median_pe: float | None
    sector_median_price_to_fcf: float | None
    industry_median_price_to_fcf: float | None
    sector_median_ev_ebitda: float | None
    industry_median_ev_ebitda: float | None
    sector_peer_sample_size: int | None
    industry_peer_sample_size: int | None
