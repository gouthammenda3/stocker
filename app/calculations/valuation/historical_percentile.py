"""Historical percentile ranking of a current valuation metric against its
own multi-year history, plus a reusable distribution summary.

A low percentile means the company is cheap *relative to its own history*
-- it does not by itself mean the company is attractively valued (see
README: low valuation must still be weighed against whether fundamentals
have deteriorated; that judgment is deliberately left to the scoring layer
and to later phases).
"""

from __future__ import annotations

import numpy as np

from app.calculations.models import HistoricalDistributionSummary

#: Spec: "Require a minimum number of valid historical observations... for
#: example minimum 12 quarterly observations." Avoids a misleading
#: percentile derived from only a handful of data points.
DEFAULT_MIN_OBSERVATIONS = 12


def calculate_historical_percentile(
    current_value: float | None,
    historical_values: list[float | None],
    *,
    min_observations: int = DEFAULT_MIN_OBSERVATIONS,
) -> float | None:
    """Return the 0-100 percentile rank of ``current_value`` within
    ``historical_values`` (the fraction of historical observations at or
    below the current value, expressed as a percentage).

    Returns ``None`` when the current value is missing or the historical
    sample is smaller than ``min_observations``.
    """
    if current_value is None:
        return None
    values = [v for v in historical_values if v is not None]
    if len(values) < min_observations:
        return None
    arr = np.asarray(values, dtype=float)
    rank = float(np.sum(arr <= current_value))
    return round(100.0 * rank / len(arr), 2)


def summarize_historical_distribution(
    historical_values: list[float | None],
    *,
    min_observations: int = DEFAULT_MIN_OBSERVATIONS,
) -> HistoricalDistributionSummary:
    """p10/p25/median/p75/p90 summary of a historical metric series, used
    both for display and as inputs to the historical-multiple fair-value
    methods."""
    values = [v for v in historical_values if v is not None]
    if len(values) < min_observations:
        return HistoricalDistributionSummary(
            sample_size=len(values), p10=None, p25=None, median=None, p75=None, p90=None
        )
    arr = np.asarray(values, dtype=float)
    p10, p25, median, p75, p90 = np.percentile(arr, [10, 25, 50, 75, 90])
    return HistoricalDistributionSummary(
        sample_size=len(values),
        p10=round(float(p10), 4),
        p25=round(float(p25), 4),
        median=round(float(median), 4),
        p75=round(float(p75), 4),
        p90=round(float(p90), 4),
    )
