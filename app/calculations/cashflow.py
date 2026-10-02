"""Free cash flow calculations.

Free Cash Flow = Operating Cash Flow - Capital Expenditures.

Data-provider convention caveat: some providers report capital expenditures
as a negative number (money leaving the business), others as a positive
magnitude. ``normalize_capex`` converts any sign convention into a positive
"cash spent" magnitude *before* FCF is computed, so FCF math is always
``ocf - abs(capex)``.
"""

from __future__ import annotations

from app.calculations.growth import yoy_growth
from app.calculations.models import FCFPattern, FCFResult
from app.calculations.trend import detect_trend


def normalize_capex(capital_expenditures: float | None) -> float | None:
    """Return capital expenditures as a positive "cash spent" magnitude."""
    if capital_expenditures is None:
        return None
    return abs(capital_expenditures)


def calculate_fcf(
    operating_cash_flow: float | None, capital_expenditures: float | None
) -> float | None:
    if operating_cash_flow is None:
        return None
    capex = normalize_capex(capital_expenditures) or 0.0
    return operating_cash_flow - capex


def fcf_margin(free_cash_flow: float | None, revenue: float | None) -> float | None:
    if free_cash_flow is None or revenue is None or revenue == 0:
        return None
    return free_cash_flow / revenue


def calculate_fcf_result(
    operating_cash_flow: float | None,
    capital_expenditures: float | None,
    revenue: float | None,
) -> FCFResult:
    fcf = calculate_fcf(operating_cash_flow, capital_expenditures)
    return FCFResult(free_cash_flow=fcf, fcf_margin=fcf_margin(fcf, revenue))


def fcf_growth_yoy(current_fcf: float | None, year_ago_fcf: float | None) -> float | None:
    """YoY FCF growth. Returns None (rather than a misleading figure) when
    the prior-year FCF was zero or negative, since percentage growth is not
    meaningful across a sign change — use ``classify_fcf_trend`` instead for
    those cases.
    """
    if year_ago_fcf is None or year_ago_fcf <= 0:
        return None
    return yoy_growth(current_fcf, year_ago_fcf)


def classify_fcf_trend(fcf_values: list[float | None], *, min_periods: int = 3) -> FCFPattern:
    """Classify a multi-quarter FCF series into a human-meaningful pattern.

    Rules (evaluated in order):
    1. Insufficient usable (non-None) observations -> INSUFFICIENT_DATA.
    2. A majority of the most recent ``min_periods`` quarters are negative
       -> NEGATIVE (persistent negative FCF is a distinct, worse case than
       merely "declining").
    3. Otherwise delegate to the generic trend detector. Because FCF can
       cross zero, ``method="diff"`` (absolute dollar change) is used when
       any observation is non-positive, avoiding the sign-flip artifacts
       that a percentage-change calculation would produce; pure positive
       series use ``method="pct_change"`` for relative-growth sensitivity.
    4. STRONGLY_INCREASING/INCREASING -> CONSISTENTLY_INCREASING,
       STABLE -> STABLE, DECREASING/STRONGLY_DECREASING -> DECLINING,
       VOLATILE/INSUFFICIENT_DATA pass through directly.
    """
    clean = [v for v in fcf_values if v is not None]
    if len(clean) < min_periods:
        return FCFPattern.INSUFFICIENT_DATA

    recent = clean[-min_periods:]
    if sum(1 for v in recent if v < 0) > len(recent) / 2:
        return FCFPattern.NEGATIVE

    method = "pct_change" if all(v > 0 for v in clean) else "diff"
    trend = detect_trend(fcf_values, method=method, min_periods=min_periods)

    mapping = {
        "STRONGLY_INCREASING": FCFPattern.CONSISTENTLY_INCREASING,
        "INCREASING": FCFPattern.CONSISTENTLY_INCREASING,
        "STABLE": FCFPattern.STABLE,
        "DECREASING": FCFPattern.DECLINING,
        "STRONGLY_DECREASING": FCFPattern.DECLINING,
        "VOLATILE": FCFPattern.VOLATILE,
        "INSUFFICIENT_DATA": FCFPattern.INSUFFICIENT_DATA,
    }
    return mapping[trend.value]
