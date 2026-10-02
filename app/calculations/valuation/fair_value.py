"""Composite fair-value estimation combining multiple deterministic
valuation methods, with full per-method auditability, plus margin-of-safety.

Each contributing method (historical P/E, peer P/E, historical Price/FCF,
peer Price/FCF, EV/EBITDA-implied, DCF) is computed independently upstream
and passed in here as a simple ``{method_name: value}`` mapping. This
module only combines them -- it never computes a valuation metric itself.
"""

from __future__ import annotations

from app.calculations.models import FairValueEstimate, FairValueMethodResult, MarginOfSafetyResult

#: Spec starting weights. Renormalized over only the methods that produced
#: a valid (non-null, positive) value for a given company, so e.g. an
#: unavailable DCF does not reduce the total -- the remaining methods still
#: sum to 100% of the combined weight.
DEFAULT_METHOD_WEIGHTS: dict[str, float] = {
    "historical_pe": 0.25,
    "peer_pe": 0.20,
    "historical_price_to_fcf": 0.15,
    "peer_price_to_fcf": 0.15,
    "ev_ebitda": 0.10,
    "dcf": 0.15,
}


def calculate_historical_multiple_fair_value(
    per_share_metric: float | None, historical_multiple: float | None
) -> float | None:
    """E.g. TTM EPS x historical median P/E, or TTM FCF/share x historical
    median Price/FCF. Use a conservative percentile (e.g. the 25th-75th
    range, not the all-time high) for the multiple when calling this from
    a service layer -- this function only does the multiplication."""
    if per_share_metric is None or historical_multiple is None or historical_multiple <= 0:
        return None
    return per_share_metric * historical_multiple


def calculate_peer_multiple_fair_value(
    per_share_metric: float | None, peer_median_multiple: float | None
) -> float | None:
    """E.g. Company EPS x industry median P/E."""
    if per_share_metric is None or peer_median_multiple is None or peer_median_multiple <= 0:
        return None
    return per_share_metric * peer_median_multiple


def combine_fair_value_methods(
    method_values: dict[str, float | None],
    *,
    weights: dict[str, float] | None = None,
) -> FairValueEstimate:
    """Combine available per-method fair values into low/base/high.

    ``base`` is the weighted average of valid methods (weights renormalized
    to sum to 1.0 over only the valid methods). ``low``/``high`` reflect
    the actual dispersion of the contributing method estimates (bounded to
    never be more extreme than ``base`` on either side), rather than an
    arbitrary +/-% band. Every method -- valid or not -- is recorded in
    ``methods`` for full auditability.
    """
    weights = weights or DEFAULT_METHOD_WEIGHTS
    valid_values = {
        method: value
        for method, value in method_values.items()
        if value is not None and value > 0
    }
    total_weight = sum(weights.get(method, 0.0) for method in valid_values)

    results: list[FairValueMethodResult] = []
    for method, raw_weight in weights.items():
        value = method_values.get(method)
        is_valid = method in valid_values
        normalized_weight = (raw_weight / total_weight) if (is_valid and total_weight > 0) else 0.0
        results.append(
            FairValueMethodResult(
                method=method,
                value=value,
                weight=round(normalized_weight, 4),
                is_valid=is_valid,
                reason=None if is_valid else "missing_or_invalid_method_input",
            )
        )

    if not valid_values or total_weight <= 0:
        return FairValueEstimate(low=None, base=None, high=None, methods=tuple(results))

    base = sum(method_values[m] * (weights.get(m, 0.0) / total_weight) for m in valid_values)
    low = min(min(valid_values.values()), base)
    high = max(max(valid_values.values()), base)

    return FairValueEstimate(
        low=round(low, 2), base=round(base, 2), high=round(high, 2), methods=tuple(results)
    )


def calculate_margin_of_safety(
    market_price: float | None, fair_value: FairValueEstimate
) -> MarginOfSafetyResult | None:
    """Margin of Safety = (Fair Value - Current Price) / Fair Value,
    computed against the low/base/high fair-value estimates. Returns
    ``None`` entirely when there is no market price to compare against.
    """
    if market_price is None or market_price <= 0:
        return None

    def _margin(fair: float | None) -> float | None:
        if fair is None or fair <= 0:
            return None
        return round((fair - market_price) / fair, 4)

    return MarginOfSafetyResult(
        market_price=market_price,
        fair_value_low=fair_value.low,
        fair_value_base=fair_value.base,
        fair_value_high=fair_value.high,
        margin_of_safety_low=_margin(fair_value.low),
        margin_of_safety_base=_margin(fair_value.base),
        margin_of_safety_high=_margin(fair_value.high),
    )
