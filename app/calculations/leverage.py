"""Leverage (debt) calculations."""

from __future__ import annotations

from app.calculations.models import LeverageResult


def debt_to_equity(
    total_debt: float | None, shareholders_equity: float | None
) -> float | None:
    """Total Debt / Shareholders Equity.

    Returns ``None`` when equity is missing, zero, or negative. Negative
    equity makes the ratio sign-flip into a nonsensical "negative leverage"
    reading; callers should treat it as a distinct risk flag
    (``LeverageResult.negative_equity``) rather than trust the raw ratio.
    """
    if total_debt is None or shareholders_equity is None or shareholders_equity <= 0:
        return None
    return total_debt / shareholders_equity


def debt_to_assets(total_debt: float | None, total_assets: float | None) -> float | None:
    if total_debt is None or total_assets is None or total_assets == 0:
        return None
    return total_debt / total_assets


def calculate_leverage(
    total_debt: float | None,
    shareholders_equity: float | None,
    total_assets: float | None,
) -> LeverageResult:
    negative_equity = shareholders_equity is not None and shareholders_equity < 0
    return LeverageResult(
        debt_to_equity=debt_to_equity(total_debt, shareholders_equity),
        debt_to_assets=debt_to_assets(total_debt, total_assets),
        negative_equity=negative_equity,
    )
