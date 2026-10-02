"""Peer-group median comparison with explicit outlier handling.

Peer groups are small, finite samples where a single extreme observation
(e.g. a P/E of 800 from a company with near-zero earnings) can distort a
median. This module documents and implements two independent safeguards:

1. A hard sanity bound -- values whose absolute magnitude exceeds the bound
   are dropped entirely before any statistic is computed.
2. Optional winsorization -- remaining values are clamped to the
   [lower_pct, upper_pct] percentile range rather than dropped, which
   preserves sample size while limiting the influence of moderate outliers.
"""

from __future__ import annotations

import numpy as np

from app.calculations.models import PeerComparisonResult

#: Absolute-magnitude ceiling for any single peer observation. Chosen to be
#: generous (so legitimately high-multiple growth companies are not
#: dropped) while still excluding obviously broken ratios caused by
#: near-zero denominators.
DEFAULT_SANITY_BOUND = 200.0
DEFAULT_WINSORIZE_LOWER_PCT = 5.0
DEFAULT_WINSORIZE_UPPER_PCT = 95.0

#: Spec: avoid misleading peer medians from a tiny sample.
DEFAULT_MIN_PEER_SAMPLE = 3


def filter_peer_outliers(
    values: list[float | None], *, sanity_bound: float = DEFAULT_SANITY_BOUND
) -> list[float]:
    """Drop missing values and any value whose absolute magnitude exceeds
    ``sanity_bound`` before peer statistics are computed."""
    return [v for v in values if v is not None and abs(v) <= sanity_bound]


def winsorize(
    values: list[float],
    *,
    lower_pct: float = DEFAULT_WINSORIZE_LOWER_PCT,
    upper_pct: float = DEFAULT_WINSORIZE_UPPER_PCT,
) -> list[float]:
    """Clamp each value into the [lower_pct, upper_pct] percentile range of
    the sample itself. A no-op for samples too small to have a meaningful
    percentile spread."""
    if len(values) < 2:
        return list(values)
    arr = np.asarray(values, dtype=float)
    lower, upper = np.percentile(arr, [lower_pct, upper_pct])
    return [float(v) for v in np.clip(arr, lower, upper)]


def calculate_peer_median(
    peer_values: list[float | None],
    *,
    sanity_bound: float = DEFAULT_SANITY_BOUND,
    apply_winsorization: bool = True,
    min_sample: int = DEFAULT_MIN_PEER_SAMPLE,
) -> tuple[float | None, int]:
    """Return ``(median, sample_size_used)``. The sample size reflects the
    count *after* outlier filtering, so it is always auditable against the
    raw peer-group size."""
    filtered = filter_peer_outliers(peer_values, sanity_bound=sanity_bound)
    if len(filtered) < min_sample:
        return None, len(filtered)
    values = winsorize(filtered) if apply_winsorization else filtered
    return float(np.median(values)), len(filtered)


def calculate_relative_discount(
    company_value: float | None, peer_median: float | None
) -> float | None:
    """(company_value / peer_median) - 1.

    Negative => the company trades below the peer median on this metric;
    positive => it trades above. Phase 2 only measures this difference --
    it does not conclude the discount/premium is justified or unjustified.
    """
    if company_value is None or peer_median is None or peer_median == 0:
        return None
    return (company_value / peer_median) - 1.0


def compare_to_peers(
    company_value: float | None,
    peer_values: list[float | None],
    *,
    sanity_bound: float = DEFAULT_SANITY_BOUND,
    apply_winsorization: bool = True,
    min_sample: int = DEFAULT_MIN_PEER_SAMPLE,
) -> PeerComparisonResult:
    if company_value is None:
        return PeerComparisonResult(
            company_value=None,
            peer_median=None,
            peer_sample_size=0,
            relative_discount=None,
            reason="missing_company_value",
        )

    median, sample_size = calculate_peer_median(
        peer_values,
        sanity_bound=sanity_bound,
        apply_winsorization=apply_winsorization,
        min_sample=min_sample,
    )
    if median is None:
        return PeerComparisonResult(
            company_value=company_value,
            peer_median=None,
            peer_sample_size=sample_size,
            relative_discount=None,
            reason="insufficient_peer_sample",
        )

    return PeerComparisonResult(
        company_value=company_value,
        peer_median=median,
        peer_sample_size=sample_size,
        relative_discount=calculate_relative_discount(company_value, median),
    )
