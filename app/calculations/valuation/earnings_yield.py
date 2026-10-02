"""Earnings Yield = TTM Net Income / Market Cap, i.e. the inverse of P/E
expressed as a direct percentage return. Provides an intuitive comparison
against other asset classes (e.g. bond yields) in later phases.
"""

from __future__ import annotations

from app.calculations.models import ValuationMetricResult


def calculate_earnings_yield(
    market_cap: float | None, net_income_ttm: float | None
) -> ValuationMetricResult:
    """Like FCF yield, a negative earnings yield is meaningful (the company
    is losing money relative to its market cap) and is returned rather
    than nulled."""
    if market_cap is None or market_cap <= 0:
        return ValuationMetricResult(value=None, reason="missing_market_cap")
    if net_income_ttm is None:
        return ValuationMetricResult(value=None, reason="missing_ttm_earnings")
    return ValuationMetricResult(value=net_income_ttm / market_cap)


def calculate_earnings_yield_from_pe(pe_ratio: float | None) -> ValuationMetricResult:
    """1 / P/E. Only valid for a strictly positive P/E (P/E is already
    nulled for negative/near-zero earnings upstream, so this stays
    consistent with that rule). Prefer ``calculate_earnings_yield`` when
    market cap and net income are both directly available.
    """
    if pe_ratio is None or pe_ratio <= 0:
        return ValuationMetricResult(value=None, reason="missing_or_invalid_pe_ratio")
    return ValuationMetricResult(value=1.0 / pe_ratio)
