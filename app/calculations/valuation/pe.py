"""Price-to-Earnings ratio.

A "negative P/E" is not economically meaningful (it does not mean cheap),
so a negative or near-zero TTM earnings figure is explicitly nulled with a
machine-readable reason rather than returned as a misleading number.
"""

from __future__ import annotations

from app.calculations.models import ValuationMetricResult

#: An implied multiple above this ceiling means the earnings denominator is
#: so close to zero that the ratio is not a meaningful valuation signal.
MAX_REASONABLE_PE = 500.0


def calculate_pe_ratio(
    market_price: float | None, eps_diluted_ttm: float | None
) -> ValuationMetricResult:
    """P/E = Market Price / Diluted TTM EPS."""
    if market_price is None or market_price <= 0:
        return ValuationMetricResult(value=None, reason="missing_market_price")
    if eps_diluted_ttm is None:
        return ValuationMetricResult(value=None, reason="missing_ttm_earnings")
    if eps_diluted_ttm < 0:
        return ValuationMetricResult(value=None, reason="negative_ttm_earnings")
    if eps_diluted_ttm == 0 or market_price / eps_diluted_ttm > MAX_REASONABLE_PE:
        return ValuationMetricResult(value=None, reason="near_zero_ttm_earnings")
    return ValuationMetricResult(value=market_price / eps_diluted_ttm)


def calculate_pe_ratio_from_market_cap(
    market_cap: float | None, net_income_ttm: float | None
) -> ValuationMetricResult:
    """Equivalent P/E formulation = Market Cap / Net Income TTM.

    Useful when diluted EPS is unavailable but market cap and net income
    are. Both formulations should produce the same result when all inputs
    are present and consistent.
    """
    if market_cap is None or market_cap <= 0:
        return ValuationMetricResult(value=None, reason="missing_market_cap")
    if net_income_ttm is None:
        return ValuationMetricResult(value=None, reason="missing_ttm_earnings")
    if net_income_ttm < 0:
        return ValuationMetricResult(value=None, reason="negative_ttm_earnings")
    if net_income_ttm == 0 or market_cap / net_income_ttm > MAX_REASONABLE_PE:
        return ValuationMetricResult(value=None, reason="near_zero_ttm_earnings")
    return ValuationMetricResult(value=market_cap / net_income_ttm)
