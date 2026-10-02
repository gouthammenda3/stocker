"""Deterministic valuation scoring.

Each ``score_*`` function returns points earned out of its configured
weight (0..weight). ``calculate_valuation_score`` sums the components into
a final 0-100 score, using the spec's starting weights (Historical 25 /
Peer 20 / FCF 20 / Earnings 15 / Intrinsic Value 20 = 100).

Scoring philosophy (see README): a higher score means the stock appears
*cheaper relative to reasonable benchmarks*, not that it is a good
investment. No single metric can dominate the score -- each component
blends multiple independent signals, and components intentionally do not
overlap (e.g. the FCF component scores the *level* of FCF yield, while the
historical/peer components already cover Price/FCF *relative* readings).
This score must never be combined with the Phase 1 Fundamental Score;
quality and valuation remain separate concepts.
"""

from __future__ import annotations

from app.calculations.models import ValuationInputs, ValuationScoreResult

#: Neutral fraction applied when an underlying signal is missing, matching
#: the Phase 1 scoring convention of not rewarding or punishing absent data.
_NEUTRAL_FRACTION = 0.4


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


# ---------------------------------------------------------------------------
# Historical valuation (lower percentile == cheaper relative to own history)
# ---------------------------------------------------------------------------


def score_historical_valuation(
    pe_percentile: float | None,
    price_to_fcf_percentile: float | None,
    ev_ebitda_percentile: float | None,
    *,
    weight: float = 25.0,
) -> float:
    """Average the available 0-100 historical percentiles and invert them
    (a 20th-percentile P/E, i.e. historically cheap, earns a high
    fraction)."""
    percentiles = [
        p for p in (pe_percentile, price_to_fcf_percentile, ev_ebitda_percentile) if p is not None
    ]
    if not percentiles:
        return weight * _NEUTRAL_FRACTION
    average_percentile = sum(percentiles) / len(percentiles)
    fraction = 1.0 - (average_percentile / 100.0)
    return weight * fraction


# ---------------------------------------------------------------------------
# Peer-relative valuation (negative discount == cheaper than peers)
# ---------------------------------------------------------------------------

_PEER_DISCOUNT_POINTS = [(-0.40, 1.0), (0.0, 0.5), (0.40, 0.0)]


def score_peer_valuation(
    pe_relative_discount: float | None,
    price_to_fcf_relative_discount: float | None,
    ev_ebitda_relative_discount: float | None,
    *,
    weight: float = 20.0,
) -> float:
    discounts = [
        d
        for d in (pe_relative_discount, price_to_fcf_relative_discount, ev_ebitda_relative_discount)
        if d is not None
    ]
    if not discounts:
        return weight * _NEUTRAL_FRACTION
    average_discount = sum(discounts) / len(discounts)
    fraction = _piecewise_linear(average_discount, _PEER_DISCOUNT_POINTS)
    return weight * fraction


# ---------------------------------------------------------------------------
# Cash-flow valuation (absolute FCF-yield level)
# ---------------------------------------------------------------------------

_FCF_YIELD_POINTS = [(-0.05, 0.0), (0.0, 0.3), (0.04, 0.5), (0.08, 0.75), (0.12, 1.0)]


def score_fcf_valuation(fcf_yield: float | None, *, weight: float = 20.0) -> float:
    """Higher FCF yield (more cash generated per dollar of market cap) is
    cheaper and earns a higher fraction; a negative yield earns close to
    zero."""
    if fcf_yield is None:
        return weight * _NEUTRAL_FRACTION
    fraction = _piecewise_linear(fcf_yield, _FCF_YIELD_POINTS)
    return weight * fraction


# ---------------------------------------------------------------------------
# Earnings valuation (absolute earnings-yield level)
# ---------------------------------------------------------------------------

_EARNINGS_YIELD_POINTS = [(-0.05, 0.0), (0.0, 0.3), (0.04, 0.5), (0.08, 0.75), (0.12, 1.0)]


def score_earnings_valuation(earnings_yield: float | None, *, weight: float = 15.0) -> float:
    if earnings_yield is None:
        return weight * _NEUTRAL_FRACTION
    fraction = _piecewise_linear(earnings_yield, _EARNINGS_YIELD_POINTS)
    return weight * fraction


# ---------------------------------------------------------------------------
# Intrinsic value / fair-value discount
# ---------------------------------------------------------------------------

_MARGIN_OF_SAFETY_POINTS = [(-0.30, 0.0), (0.0, 0.4), (0.20, 0.75), (0.40, 1.0)]


def score_intrinsic_value(margin_of_safety_base: float | None, *, weight: float = 20.0) -> float:
    """Margin of Safety vs. the composite base fair-value estimate."""
    if margin_of_safety_base is None:
        return weight * _NEUTRAL_FRACTION
    fraction = _piecewise_linear(margin_of_safety_base, _MARGIN_OF_SAFETY_POINTS)
    return weight * fraction


# ---------------------------------------------------------------------------
# Aggregate
# ---------------------------------------------------------------------------


def calculate_valuation_score(
    inputs: ValuationInputs,
    *,
    weight_historical: float = 25.0,
    weight_peer: float = 20.0,
    weight_fcf: float = 20.0,
    weight_earnings: float = 15.0,
    weight_intrinsic: float = 20.0,
) -> ValuationScoreResult:
    historical_score = score_historical_valuation(
        inputs.pe_historical_percentile,
        inputs.price_to_fcf_historical_percentile,
        inputs.ev_ebitda_historical_percentile,
        weight=weight_historical,
    )
    peer_score = score_peer_valuation(
        inputs.pe_peer.relative_discount,
        inputs.price_to_fcf_peer.relative_discount,
        inputs.ev_ebitda_peer.relative_discount,
        weight=weight_peer,
    )
    fcf_score = score_fcf_valuation(inputs.fcf_yield.value, weight=weight_fcf)
    earnings_score = score_earnings_valuation(inputs.earnings_yield.value, weight=weight_earnings)
    intrinsic_score = score_intrinsic_value(
        inputs.margin_of_safety.margin_of_safety_base if inputs.margin_of_safety else None,
        weight=weight_intrinsic,
    )

    total = historical_score + peer_score + fcf_score + earnings_score + intrinsic_score

    return ValuationScoreResult(
        historical_valuation_score=round(historical_score, 2),
        peer_valuation_score=round(peer_score, 2),
        cashflow_valuation_score=round(fcf_score, 2),
        earnings_valuation_score=round(earnings_score, 2),
        intrinsic_value_score=round(intrinsic_score, 2),
        valuation_score=round(total, 2),
        inputs=inputs,
    )
