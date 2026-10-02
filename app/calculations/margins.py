"""Profit margin calculations (gross / operating / net) and their trends."""

from __future__ import annotations

from app.calculations.models import TrendDirection
from app.calculations.trend import detect_trend


def gross_margin(gross_profit: float | None, revenue: float | None) -> float | None:
    if gross_profit is None or revenue is None or revenue == 0:
        return None
    return gross_profit / revenue


def operating_margin(operating_income: float | None, revenue: float | None) -> float | None:
    if operating_income is None or revenue is None or revenue == 0:
        return None
    return operating_income / revenue


def net_margin(net_income: float | None, revenue: float | None) -> float | None:
    if net_income is None or revenue is None or revenue == 0:
        return None
    return net_income / revenue


def margin_change(current_margin: float | None, previous_margin: float | None) -> float | None:
    """Percentage-point change between two margin readings."""
    if current_margin is None or previous_margin is None:
        return None
    return current_margin - previous_margin


def margin_trend(margins: list[float | None]) -> TrendDirection:
    """Trend of a margin series using point differences (``method="diff"``).

    Margins are already ratios, so a raw percentage-change would conflate
    "margin went from 20% to 22%" (a healthy +2pp expansion) with a noisy
    10% relative change; point differences are the economically meaningful
    unit here.
    """
    return detect_trend(margins, method="diff", stable_band=0.005, strong_threshold=0.03)
