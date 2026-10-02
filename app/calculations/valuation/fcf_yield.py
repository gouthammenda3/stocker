"""Free Cash Flow Yield = TTM FCF / Market Cap, stored as a decimal
(e.g. ``0.062`` == 6.2%)."""

from __future__ import annotations

from app.calculations.models import ValuationMetricResult


def calculate_fcf_yield(
    market_cap: float | None, fcf_ttm: float | None
) -> ValuationMetricResult:
    """Unlike Price-to-FCF, a negative yield *is* a meaningful reading (the
    company is burning cash relative to its market cap) and is returned
    rather than nulled. Only a missing/invalid market cap or FCF figure
    produces a null result.
    """
    if market_cap is None or market_cap <= 0:
        return ValuationMetricResult(value=None, reason="missing_market_cap")
    if fcf_ttm is None:
        return ValuationMetricResult(value=None, reason="missing_ttm_fcf")
    return ValuationMetricResult(value=fcf_ttm / market_cap)
