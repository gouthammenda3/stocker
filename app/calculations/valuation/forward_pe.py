"""Forward Price-to-Earnings ratio.

Phase 2 ships no analyst-estimate provider (see README "Known Limitations"),
so in practice this will usually return ``reason="missing_forward_eps_estimate"``.
The calculation itself -- including the critical no-look-ahead-bias guard --
is fully implemented and unit tested so a real estimate provider can be
plugged in later without touching this module.
"""

from __future__ import annotations

from datetime import date

from app.calculations.models import ForwardEpsEstimate, ValuationMetricResult


def calculate_forward_pe(
    market_price: float | None,
    forward_eps: ForwardEpsEstimate | None,
    *,
    as_of_date: date | None = None,
) -> ValuationMetricResult:
    """Forward P/E = Current Price / Expected Forward EPS.

    When ``as_of_date`` is supplied (historical/backtest calculation), an
    estimate whose ``estimate_date`` is *after* ``as_of_date`` was not yet
    knowable on that date and must be rejected -- this is the primary
    look-ahead-bias guard for this metric.
    """
    if market_price is None or market_price <= 0:
        return ValuationMetricResult(value=None, reason="missing_market_price")
    if forward_eps is None:
        return ValuationMetricResult(value=None, reason="missing_forward_eps_estimate")
    if as_of_date is not None and forward_eps.estimate_date > as_of_date:
        return ValuationMetricResult(value=None, reason="forward_estimate_not_yet_available")
    if forward_eps.eps_estimate <= 0:
        return ValuationMetricResult(value=None, reason="non_positive_forward_eps_estimate")
    return ValuationMetricResult(value=market_price / forward_eps.eps_estimate)
