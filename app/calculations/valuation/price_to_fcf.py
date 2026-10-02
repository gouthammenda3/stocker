"""Price-to-Free-Cash-Flow."""

from __future__ import annotations

from app.calculations.models import ValuationMetricResult

#: Mirrors ``pe.MAX_REASONABLE_PE``: an implied multiple above this ceiling
#: means TTM FCF is so close to zero that the ratio is not meaningful.
MAX_REASONABLE_MULTIPLE = 500.0


def calculate_price_to_fcf(
    market_cap: float | None, fcf_ttm: float | None
) -> ValuationMetricResult:
    """Price-to-FCF = Market Cap / TTM Free Cash Flow.

    Negative FCF is handled explicitly (nulled, like a negative P/E) since
    a "negative Price/FCF multiple" is not a meaningful valuation reading.
    """
    if market_cap is None or market_cap <= 0:
        return ValuationMetricResult(value=None, reason="missing_market_cap")
    if fcf_ttm is None:
        return ValuationMetricResult(value=None, reason="missing_ttm_fcf")
    if fcf_ttm < 0:
        return ValuationMetricResult(value=None, reason="negative_ttm_fcf")
    if fcf_ttm == 0 or market_cap / fcf_ttm > MAX_REASONABLE_MULTIPLE:
        return ValuationMetricResult(value=None, reason="near_zero_ttm_fcf")
    return ValuationMetricResult(value=market_cap / fcf_ttm)
