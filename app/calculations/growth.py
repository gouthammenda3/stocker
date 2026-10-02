"""Revenue growth calculations.

Quarter-over-quarter (QoQ) and year-over-year (YoY) growth, plus trend
consistency of the YoY growth-rate series itself (so an accelerating
improvement — e.g. +7%, +9%, +11%, +14% — is recognized as a strong,
improving trend rather than just "the latest quarter was positive").
"""

from __future__ import annotations

from app.calculations.models import TrendDirection
from app.calculations.trend import detect_trend


def qoq_growth(current: float | None, previous: float | None) -> float | None:
    """Quarter-over-quarter growth: current / previous - 1."""
    if current is None or previous is None or previous == 0:
        return None
    return (current / previous) - 1


def yoy_growth(current: float | None, year_ago: float | None) -> float | None:
    """Year-over-year growth: current quarter vs. same quarter prior year."""
    if current is None or year_ago is None or year_ago == 0:
        return None
    return (current / year_ago) - 1


def qoq_growth_series(values: list[float | None]) -> list[float | None]:
    """QoQ growth for an ascending (oldest->newest) series of values."""
    return [qoq_growth(curr, prev) for prev, curr in zip(values, values[1:])]


def yoy_growth_series(values: list[float | None]) -> list[float | None]:
    """YoY growth for an ascending (oldest->newest) series, offset by 4 quarters."""
    return [yoy_growth(values[i], values[i - 4]) for i in range(4, len(values))]


def revenue_growth_trend(yoy_growth_values: list[float | None]) -> TrendDirection:
    """Trend of the YoY revenue growth-rate series itself.

    Uses ``method="diff"`` because the input is already a rate (percentage),
    so the meaningful "change" between periods is the percentage-point
    difference, not a percent-change-of-a-percent-change.
    """
    return detect_trend(yoy_growth_values, method="diff")
