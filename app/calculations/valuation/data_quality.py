"""Data-quality tiering and confidence scoring for a valuation result.

``DataQuality`` (HIGH/MEDIUM/LOW/INSUFFICIENT) and the numeric
``valuation_confidence_score`` are deliberately kept separate from the
``valuation_score`` itself: a stock can appear cheap on the available
metrics (high valuation_score) while the data behind that read is thin
(low confidence) -- see README "Scoring Philosophy".
"""

from __future__ import annotations

from app.calculations.models import DataQuality

#: Spec: minimum 12 quarterly observations for a trustworthy historical
#: percentile.
MIN_HISTORICAL_SAMPLE_FOR_HIGH = 12
MIN_PEER_SAMPLE_FOR_HIGH = 3


def assess_data_quality(
    *,
    has_market_price: bool,
    valid_metric_count: int,
    historical_sample_size: int,
    peer_sample_size: int,
    fcf_is_stable: bool,
) -> DataQuality:
    """Deterministic tiering based on input completeness.

    - INSUFFICIENT: no market price, or zero valid valuation metrics --
      nothing meaningful can be shown at all.
    - LOW / MEDIUM / HIGH: scored by how many of
      {>=3 valid metrics, sufficient historical depth, sufficient peer
      sample, stable cash flow} are satisfied.
    """
    if not has_market_price or valid_metric_count == 0:
        return DataQuality.INSUFFICIENT

    satisfied = 0
    if valid_metric_count >= 3:
        satisfied += 1
    if historical_sample_size >= MIN_HISTORICAL_SAMPLE_FOR_HIGH:
        satisfied += 1
    if peer_sample_size >= MIN_PEER_SAMPLE_FOR_HIGH:
        satisfied += 1
    if fcf_is_stable:
        satisfied += 1

    if satisfied >= 4:
        return DataQuality.HIGH
    if satisfied >= 2:
        return DataQuality.MEDIUM
    return DataQuality.LOW


_CONFIDENCE_BASE: dict[DataQuality, float] = {
    DataQuality.HIGH: 85.0,
    DataQuality.MEDIUM: 60.0,
    DataQuality.LOW: 35.0,
    DataQuality.INSUFFICIENT: 10.0,
}


def calculate_valuation_confidence(
    quality: DataQuality,
    *,
    valid_metric_count: int,
    historical_sample_size: int,
    peer_sample_size: int,
) -> float:
    """0-100 confidence score, starting from a base per quality tier with
    small continuous bonuses for metric coverage / historical depth / peer
    depth, capped at 100."""
    base = _CONFIDENCE_BASE[quality]
    metric_bonus = min(valid_metric_count, 7) * 1.5
    history_bonus = min(historical_sample_size / 40.0 * 10.0, 10.0)
    peer_bonus = min(peer_sample_size / 10.0 * 5.0, 5.0)
    return round(min(base + metric_bonus + history_bonus + peer_bonus, 100.0), 2)
