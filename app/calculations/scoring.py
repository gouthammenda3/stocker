"""Deterministic fundamental scoring.

Each ``score_*`` function returns points earned out of its configured
weight (0..weight), never using an LLM and never considering only a single
quarter in isolation. ``calculate_fundamental_score`` sums the components
into a final 0-100 score. Weights default to the Phase 1 spec
(Revenue 15 / Margin 15 / FCF 20 / EPS 15 / ROIC 15 / Debt 10 / Cash 10 = 100)
but are parameterized so they can be tuned centrally via ``app.core.config``.

Every mapping from a raw metric to a 0..1 "fraction earned" is implemented
as an explicit piecewise-linear function over documented breakpoints, so
scoring is transparent and reproducible rather than a black box.
"""

from __future__ import annotations

from app.calculations.models import (
    EPSTransition,
    FCFPattern,
    FundamentalInputs,
    FundamentalScoreResult,
    LeverageResult,
    TrendDirection,
)

# Trend quality -> fraction earned, shared across components that have a
# TrendDirection input.
_TREND_FRACTION: dict[TrendDirection, float] = {
    TrendDirection.STRONGLY_INCREASING: 1.0,
    TrendDirection.INCREASING: 0.75,
    TrendDirection.STABLE: 0.5,
    TrendDirection.INSUFFICIENT_DATA: 0.4,
    TrendDirection.VOLATILE: 0.25,
    TrendDirection.DECREASING: 0.15,
    TrendDirection.STRONGLY_DECREASING: 0.0,
}


def _piecewise_linear(value: float, points: list[tuple[float, float]]) -> float:
    """Interpolate ``value`` along a sorted list of (x, y) breakpoints,
    clamping to the first/last y outside the covered range."""
    if value <= points[0][0]:
        return points[0][1]
    if value >= points[-1][0]:
        return points[-1][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x0 <= value <= x1:
            if x1 == x0:
                return y1
            frac = (value - x0) / (x1 - x0)
            return y0 + frac * (y1 - y0)
    return points[-1][1]  # pragma: no cover - unreachable given sorted points


def _trend_fraction(trend: TrendDirection) -> float:
    return _TREND_FRACTION[trend]


# ---------------------------------------------------------------------------
# Revenue
# ---------------------------------------------------------------------------

_REVENUE_GROWTH_POINTS = [(-0.10, 0.0), (0.0, 0.4), (0.05, 0.7), (0.15, 1.0)]


def score_revenue(
    revenue_growth_yoy: float | None,
    revenue_growth_trend: TrendDirection,
    *,
    weight: float = 15.0,
) -> float:
    """70% magnitude of YoY revenue growth, 30% trend consistency/acceleration."""
    growth_fraction = (
        0.4 if revenue_growth_yoy is None else _piecewise_linear(revenue_growth_yoy, _REVENUE_GROWTH_POINTS)
    )
    trend_fraction = _trend_fraction(revenue_growth_trend)
    return weight * (0.7 * growth_fraction + 0.3 * trend_fraction)


# ---------------------------------------------------------------------------
# Operating margin
# ---------------------------------------------------------------------------

_MARGIN_LEVEL_POINTS = [(0.0, 0.0), (0.05, 0.4), (0.15, 0.7), (0.30, 1.0)]


def score_margin(
    operating_margin: float | None,
    operating_margin_trend: TrendDirection,
    *,
    weight: float = 15.0,
) -> float:
    """50% healthy absolute margin level, 50% margin trend (expanding/stable
    vs. deteriorating)."""
    level_fraction = (
        0.3 if operating_margin is None else _piecewise_linear(operating_margin, _MARGIN_LEVEL_POINTS)
    )
    trend_fraction = _trend_fraction(operating_margin_trend)
    return weight * (0.5 * level_fraction + 0.5 * trend_fraction)


# ---------------------------------------------------------------------------
# Free cash flow
# ---------------------------------------------------------------------------

_FCF_PATTERN_FRACTION: dict[FCFPattern, float] = {
    FCFPattern.CONSISTENTLY_INCREASING: 1.0,
    FCFPattern.STABLE: 0.65,
    FCFPattern.INSUFFICIENT_DATA: 0.4,
    FCFPattern.VOLATILE: 0.35,
    FCFPattern.DECLINING: 0.15,
    FCFPattern.NEGATIVE: 0.0,
}
_FCF_GROWTH_POINTS = [(-0.10, 0.0), (0.0, 0.4), (0.10, 0.7), (0.20, 1.0)]
_FCF_MARGIN_POINTS = [(0.0, 0.0), (0.05, 0.5), (0.15, 0.85), (0.25, 1.0)]


def score_fcf(
    fcf_pattern: FCFPattern,
    fcf_growth_yoy: float | None,
    fcf_margin: float | None,
    *,
    weight: float = 20.0,
) -> float:
    """50% multi-quarter FCF pattern, 25% YoY FCF growth, 25% FCF margin.

    Persistent positive FCF is weighted most heavily (via the pattern
    component) per the Phase 1 scoring philosophy.
    """
    pattern_fraction = _FCF_PATTERN_FRACTION[fcf_pattern]
    growth_fraction = 0.4 if fcf_growth_yoy is None else _piecewise_linear(fcf_growth_yoy, _FCF_GROWTH_POINTS)
    margin_fraction = 0.4 if fcf_margin is None else _piecewise_linear(fcf_margin, _FCF_MARGIN_POINTS)
    return weight * (0.5 * pattern_fraction + 0.25 * growth_fraction + 0.25 * margin_fraction)


# ---------------------------------------------------------------------------
# EPS
# ---------------------------------------------------------------------------

_EPS_GROWTH_POINTS = [(-0.10, 0.0), (0.0, 0.4), (0.10, 0.7), (0.25, 1.0)]


def score_eps(
    eps_growth_yoy: float | None,
    eps_transition: EPSTransition,
    eps_growth_trend: TrendDirection,
    *,
    weight: float = 15.0,
) -> float:
    """70% growth magnitude (with explicit transition handling), 30% trend.

    A loss-to-profit transition is rewarded strongly but capped below the
    maximum, and always moderated by the 30% trend weighting, so a single
    standout quarter cannot alone produce a perfect score.
    """
    if eps_transition == EPSTransition.TURNED_PROFITABLE:
        growth_fraction = 0.85
    elif eps_transition == EPSTransition.TURNED_UNPROFITABLE:
        growth_fraction = 0.0
    elif eps_growth_yoy is None:
        growth_fraction = 0.4
    else:
        growth_fraction = _piecewise_linear(eps_growth_yoy, _EPS_GROWTH_POINTS)

    trend_fraction = _trend_fraction(eps_growth_trend)
    return weight * (0.7 * growth_fraction + 0.3 * trend_fraction)


# ---------------------------------------------------------------------------
# ROIC
# ---------------------------------------------------------------------------

_ROIC_POINTS = [(0.0, 0.0), (0.05, 0.4), (0.10, 0.7), (0.20, 1.0)]


def score_roic(roic: float | None, *, weight: float = 15.0) -> float:
    """Reward strong, durable returns on invested capital.

    Phase 1 note: thresholds are industry-agnostic. Sector-aware scoring
    (e.g. different expectations for capital-intensive utilities vs.
    asset-light software) is a documented future enhancement.
    """
    fraction = 0.4 if roic is None else _piecewise_linear(roic, _ROIC_POINTS)
    return weight * fraction


# ---------------------------------------------------------------------------
# Debt / leverage
# ---------------------------------------------------------------------------

_DEBT_TO_EQUITY_POINTS = [(0.0, 0.75), (0.3, 0.85), (0.6, 1.0), (1.0, 0.6), (2.0, 0.2), (3.0, 0.0)]


def score_debt(leverage: LeverageResult, *, weight: float = 10.0) -> float:
    """Reward manageable leverage; do not assume zero debt is optimal.

    A sweet spot around D/E 0.3-0.6 scores highest; very high leverage is
    penalized heavily. Negative shareholders' equity is treated as a
    distinct, heavily-penalized risk flag rather than computing a
    sign-flipped ratio.
    """
    if leverage.negative_equity:
        return weight * 0.15
    if leverage.debt_to_equity is None:
        return weight * 0.5
    fraction = _piecewise_linear(leverage.debt_to_equity, _DEBT_TO_EQUITY_POINTS)
    return weight * fraction


# ---------------------------------------------------------------------------
# Cash / balance-sheet strength
# ---------------------------------------------------------------------------

_CASH_TO_DEBT_POINTS = [(0.0, 0.2), (0.25, 0.5), (0.5, 0.75), (1.0, 1.0)]
_CASH_TO_ASSETS_POINTS = [(0.0, 0.2), (0.05, 0.5), (0.15, 0.8), (0.25, 1.0)]


def score_cash(
    cash_and_equivalents: float | None,
    total_debt: float | None,
    total_assets: float | None,
    *,
    weight: float = 10.0,
) -> float:
    """Evaluate cash relative to obligations (debt) when available, else
    relative to the balance sheet as a general liquidity signal."""
    if cash_and_equivalents is None:
        return weight * 0.4

    if total_debt is not None and total_debt > 0:
        fraction = _piecewise_linear(cash_and_equivalents / total_debt, _CASH_TO_DEBT_POINTS)
    elif total_assets:
        fraction = _piecewise_linear(cash_and_equivalents / total_assets, _CASH_TO_ASSETS_POINTS)
    else:
        fraction = 0.6
    return weight * fraction


# ---------------------------------------------------------------------------
# Aggregate
# ---------------------------------------------------------------------------


def calculate_fundamental_score(
    inputs: FundamentalInputs,
    *,
    weight_revenue: float = 15.0,
    weight_margin: float = 15.0,
    weight_fcf: float = 20.0,
    weight_eps: float = 15.0,
    weight_roic: float = 15.0,
    weight_debt: float = 10.0,
    weight_cash: float = 10.0,
) -> FundamentalScoreResult:
    revenue_score = score_revenue(
        inputs.revenue_growth_yoy, inputs.revenue_growth_trend, weight=weight_revenue
    )
    margin_score = score_margin(
        inputs.operating_margin, inputs.operating_margin_trend, weight=weight_margin
    )
    fcf_score = score_fcf(
        inputs.fcf_pattern, inputs.fcf_growth_yoy, inputs.fcf_margin, weight=weight_fcf
    )
    eps_score = score_eps(
        inputs.eps_growth_yoy, inputs.eps_transition, inputs.eps_growth_trend, weight=weight_eps
    )
    roic_score = score_roic(inputs.roic, weight=weight_roic)
    debt_score = score_debt(inputs.leverage, weight=weight_debt)
    cash_score = score_cash(
        inputs.cash_and_equivalents, inputs.total_debt, inputs.total_assets, weight=weight_cash
    )

    total = revenue_score + margin_score + fcf_score + eps_score + roic_score + debt_score + cash_score

    return FundamentalScoreResult(
        revenue_score=round(revenue_score, 2),
        margin_score=round(margin_score, 2),
        free_cash_flow_score=round(fcf_score, 2),
        eps_score=round(eps_score, 2),
        roic_score=round(roic_score, 2),
        debt_score=round(debt_score, 2),
        cash_score=round(cash_score, 2),
        fundamental_score=round(total, 2),
        inputs=inputs,
    )
