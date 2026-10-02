"""EPS growth and ROIC calculations."""

from __future__ import annotations

from app.calculations.models import EPSGrowthResult, EPSTransition, TrendDirection
from app.calculations.trend import detect_trend

#: Default estimated effective tax rate used in the NOPAT approximation when
#: a company-specific effective rate cannot be derived from reported data.
#: Approximates the US federal statutory corporate rate; documented as a
#: simplification to be refined (e.g. trailing effective tax rate) later.
DEFAULT_ESTIMATED_TAX_RATE = 0.21


def eps_growth(current: float | None, prior: float | None) -> EPSGrowthResult:
    """Compare EPS between two periods (QoQ or YoY depending on caller).

    Negative-to-positive (and positive-to-negative) transitions are called
    out explicitly via ``EPSTransition`` instead of producing a misleading
    percentage (e.g. going from -$0.10 to $0.05 is not "a -150% decline").
    """
    if current is None or prior is None:
        return EPSGrowthResult(growth=None, transition=EPSTransition.UNKNOWN)

    if prior < 0 and current >= 0:
        return EPSGrowthResult(growth=None, transition=EPSTransition.TURNED_PROFITABLE)
    if prior > 0 and current < 0:
        return EPSGrowthResult(growth=None, transition=EPSTransition.TURNED_UNPROFITABLE)
    if prior < 0 and current < 0:
        # Still negative: report the (directional) % change in loss size,
        # where a smaller loss is "improving".
        growth = (current - prior) / abs(prior)
        return EPSGrowthResult(growth=growth, transition=EPSTransition.STILL_NEGATIVE)
    if prior == 0:
        return EPSGrowthResult(growth=None, transition=EPSTransition.UNKNOWN)

    return EPSGrowthResult(growth=(current / prior) - 1, transition=EPSTransition.NORMAL)


def eps_growth_trend(eps_values: list[float | None]) -> TrendDirection:
    """Multi-quarter EPS direction using point differences.

    ``method="diff"`` is used because EPS routinely crosses zero, which
    makes percent-change both undefined (at zero) and sign-ambiguous
    (around zero); absolute per-share dollar change remains meaningful
    across the full range.
    """
    return detect_trend(eps_values, method="diff", stable_band=0.02, strong_threshold=0.15)


def calculate_roic(
    operating_income: float | None,
    total_debt: float | None,
    shareholders_equity: float | None,
    cash_and_equivalents: float | None,
    *,
    tax_rate: float = DEFAULT_ESTIMATED_TAX_RATE,
) -> float | None:
    """Approximate Return on Invested Capital.

    Formula (documented, Phase 1 approximation)::

        NOPAT = operating_income * (1 - tax_rate)
        invested_capital = total_debt + shareholders_equity - cash_and_equivalents
        ROIC = NOPAT / invested_capital

    ``invested_capital`` nets out cash & equivalents as a proxy for "excess
    cash" not deployed in operations; this is a simplification (true excess
    cash would exclude an operating cash buffer) kept intentionally modular
    so it can be replaced without touching callers.

    Returns ``None`` when the invested capital base is non-positive, since
    ROIC is not economically meaningful (or wildly distorted) in that case.
    """
    if operating_income is None or shareholders_equity is None:
        return None

    debt = total_debt or 0.0
    cash = cash_and_equivalents or 0.0
    invested_capital = debt + shareholders_equity - cash
    if invested_capital <= 0:
        return None

    nopat = operating_income * (1 - tax_rate)
    return nopat / invested_capital
