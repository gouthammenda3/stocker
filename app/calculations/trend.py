"""Reusable, documented trend-detection for quarterly financial series.

Method
------
Given a chronologically ordered (oldest -> newest) series of values:

1. Drop ``None`` gaps (missing-data handling is the caller's responsibility
   to log; this function only needs the remaining ordered values).
2. Compute consecutive period-over-period "changes":
   - ``method="pct_change"``: ``(curr - prev) / abs(prev)`` — appropriate
     for level series such as revenue or free cash flow.
   - ``method="diff"``: ``curr - prev`` — appropriate for series that are
     already ratios/rates (e.g. operating margin, or a YoY growth-rate
     series), where a further percentage-of-a-percentage would be
     misleading or undefined at zero.
3. ``mean_change``: average change -> overall direction & magnitude.
4. ``consistency``: fraction of changes sharing ``mean_change``'s sign ->
   how uniform the direction is across *all* observed periods, not just the
   first vs. the last (deliberately avoids `latest > previous` style
   single-point comparisons).
5. ``volatility_ratio``: ``stdev(changes) / (abs(mean_change) + eps)`` ->
   dispersion of the series relative to its average signal. A high ratio
   means the series whips back and forth even if its average direction is
   positive. This relative measure is only trusted when the absolute
   dispersion (``stdev(changes)``) also exceeds ``stable_band`` — otherwise
   a genuinely flat, low-noise series with a near-zero mean would spuriously
   register as "volatile" due to dividing by a tiny mean.
6. A linear-regression slope (``numpy.polyfit``) of the change sequence
   detects *acceleration*: if each successive change is itself larger than
   the last (e.g. QoQ growth rates of +7%, +9%, +11%, +14%), the slope is
   positive and the series is classified as STRONGLY_INCREASING even if
   ``mean_change`` alone would only cross the INCREASING threshold.

Classification thresholds are keyword arguments with sensible defaults so
call sites can tune sensitivity without duplicating the algorithm.
"""

from __future__ import annotations

from collections.abc import Sequence
from statistics import mean, pstdev
from typing import Literal

import numpy as np

from app.calculations.models import TrendDirection

TrendMethod = Literal["pct_change", "diff"]

_EPS = 1e-6


def _changes(values: list[float], method: TrendMethod) -> list[float]:
    changes: list[float] = []
    for prev, curr in zip(values, values[1:]):
        if method == "pct_change":
            if prev == 0:
                continue
            changes.append((curr - prev) / abs(prev))
        else:
            changes.append(curr - prev)
    return changes


def detect_trend(
    values: Sequence[float | None],
    *,
    method: TrendMethod = "pct_change",
    min_periods: int = 3,
    stable_band: float = 0.02,
    strong_threshold: float = 0.08,
    consistency_threshold: float = 0.6,
    volatility_threshold: float = 1.25,
) -> TrendDirection:
    """Classify the direction/quality of a chronologically ordered series.

    Returns ``TrendDirection.INSUFFICIENT_DATA`` when fewer than
    ``min_periods`` usable (non-None) observations are available, since a
    reliable trend cannot be established from one or two data points.
    """
    clean = [v for v in values if v is not None]
    if len(clean) < min_periods:
        return TrendDirection.INSUFFICIENT_DATA

    changes = _changes(clean, method)
    if len(changes) < 2:
        return TrendDirection.INSUFFICIENT_DATA

    avg_change = mean(changes)
    std_change = pstdev(changes)
    sign = 1 if avg_change >= 0 else -1
    consistency = sum(1 for c in changes if (c >= 0) == (avg_change >= 0)) / len(changes)
    volatility_ratio = std_change / (abs(avg_change) + _EPS)

    # Note: volatility_ratio is a *relative* measure (dispersion / |mean|),
    # which blows up spuriously whenever the mean change is near zero even
    # if the absolute swings are tiny (e.g. a genuinely flat series with
    # noise). Gate the volatility classification on the dispersion also
    # being large in absolute terms (greater than the stable band) so a
    # near-zero-mean-but-low-noise series is correctly recognized as STABLE
    # rather than VOLATILE.
    if std_change > stable_band and (
        consistency < consistency_threshold or volatility_ratio > volatility_threshold
    ):
        return TrendDirection.VOLATILE

    if abs(avg_change) <= stable_band:
        return TrendDirection.STABLE

    # Acceleration: is the magnitude of successive changes itself trending
    # in the direction of travel?
    x = np.arange(len(changes), dtype=float)
    slope = float(np.polyfit(x, changes, 1)[0]) if len(changes) >= 2 else 0.0
    accelerating = (sign > 0 and slope > 0) or (sign < 0 and slope < 0)

    if abs(avg_change) >= strong_threshold or (accelerating and consistency >= 0.75):
        return TrendDirection.STRONGLY_INCREASING if sign > 0 else TrendDirection.STRONGLY_DECREASING

    return TrendDirection.INCREASING if sign > 0 else TrendDirection.DECREASING
