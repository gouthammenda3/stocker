"""PEG Ratio = P/E / Expected EPS Growth Rate.

Phase 2 ships no long-term earnings-growth estimate provider (see README
"Known Limitations"), so in practice this will usually return
``reason="missing_growth_estimate"``. The calculation -- including the
whole-number-percent vs. decimal growth-rate normalization the spec calls
out -- is fully implemented and unit tested so a real estimate provider can
be plugged in later.
"""

from __future__ import annotations

from app.calculations.models import ValuationMetricResult


def normalize_growth_rate_to_percent(growth_rate: float) -> float:
    """Accept either a decimal fraction (``0.15``) or a whole-number
    percent (``15``) and return the whole-number-percent form.

    Heuristic: any magnitude greater than 1.0 is assumed to already be a
    whole-number percent (``15`` == 15%); anything with magnitude <= 1.0 is
    assumed to be a decimal fraction (``0.15`` == 15%) and is multiplied by
    100. This matches typical ranges for EPS growth-rate estimates (it is
    extremely unlikely for a genuine decimal growth rate to exceed 100%,
    i.e. magnitude > 1.0).
    """
    if abs(growth_rate) > 1.0:
        return growth_rate
    return growth_rate * 100.0


def calculate_peg_ratio(
    pe_ratio: float | None, expected_eps_growth_rate: float | None
) -> ValuationMetricResult:
    """PEG = P/E / Expected EPS Growth Rate (growth rate expressed as a
    whole number, e.g. 15 for 15%, after normalization).

    Left null when the growth estimate is unavailable or non-positive, per
    the spec's instruction not to use an unreliable PEG input.
    """
    if pe_ratio is None or pe_ratio <= 0:
        return ValuationMetricResult(value=None, reason="missing_or_invalid_pe_ratio")
    if expected_eps_growth_rate is None:
        return ValuationMetricResult(value=None, reason="missing_growth_estimate")

    growth_percent = normalize_growth_rate_to_percent(expected_eps_growth_rate)
    if growth_percent <= 0:
        return ValuationMetricResult(value=None, reason="non_positive_growth_estimate")
    return ValuationMetricResult(value=pe_ratio / growth_percent)
