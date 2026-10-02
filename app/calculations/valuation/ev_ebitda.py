"""Enterprise Value and EV/EBITDA.

Enterprise Value = Market Cap + Total Debt - Cash and Cash Equivalents.

EBITDA is derived only from reported components (Operating Income + D&A);
if D&A is not available from filings, EBITDA is left null rather than
estimated from an unreliable assumption (e.g. a flat % of revenue).
"""

from __future__ import annotations

from app.calculations.models import ValuationMetricResult

#: Mirrors ``pe.MAX_REASONABLE_PE``: an implied multiple above this ceiling
#: means EBITDA is so close to zero that the ratio is not meaningful.
MAX_REASONABLE_MULTIPLE = 500.0


def calculate_enterprise_value(
    market_cap: float | None,
    total_debt: float | None,
    cash_and_equivalents: float | None,
) -> ValuationMetricResult:
    if market_cap is None or market_cap <= 0:
        return ValuationMetricResult(value=None, reason="missing_market_cap")
    debt = total_debt or 0.0
    cash = cash_and_equivalents or 0.0
    return ValuationMetricResult(value=market_cap + debt - cash)


def calculate_ebitda(
    operating_income: float | None,
    depreciation_and_amortization: float | None,
) -> ValuationMetricResult:
    """EBITDA = Operating Income + D&A (approximation, documented: this
    omits any non-operating add-backs a company-reported EBITDA figure
    might include; it is intentionally conservative and reproducible).
    """
    if operating_income is None:
        return ValuationMetricResult(value=None, reason="missing_ttm_operating_income")
    if depreciation_and_amortization is None:
        return ValuationMetricResult(
            value=None, reason="missing_depreciation_and_amortization"
        )
    return ValuationMetricResult(value=operating_income + depreciation_and_amortization)


def calculate_ev_to_ebitda(
    enterprise_value: ValuationMetricResult,
    ebitda: ValuationMetricResult,
) -> ValuationMetricResult:
    """Handles both the "negative enterprise value" and "negative EBITDA"
    edge cases explicitly -- neither produces a meaningful multiple."""
    if not enterprise_value.is_valid:
        return ValuationMetricResult(
            value=None, reason=enterprise_value.reason or "missing_enterprise_value"
        )
    if enterprise_value.value <= 0:
        return ValuationMetricResult(value=None, reason="non_positive_enterprise_value")
    if not ebitda.is_valid:
        return ValuationMetricResult(value=None, reason=ebitda.reason or "missing_ttm_ebitda")
    if ebitda.value <= 0:
        return ValuationMetricResult(value=None, reason="non_positive_ttm_ebitda")

    multiple = enterprise_value.value / ebitda.value
    if multiple > MAX_REASONABLE_MULTIPLE:
        return ValuationMetricResult(value=None, reason="near_zero_ttm_ebitda")
    return ValuationMetricResult(value=multiple)
