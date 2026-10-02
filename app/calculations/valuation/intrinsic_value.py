"""Simple, conservative discounted cash-flow (DCF) model with explicit
guardrails and bear/base/bull sensitivity scenarios.

This is deliberately a *simple* two-stage FCF-based DCF (explicit growth
years + Gordon-growth terminal value), not a full enterprise model. All
assumptions are passed in via :class:`~app.calculations.models.DCFParameters`
-- never hardcoded inside the projection math -- and are validated against
documented guardrails before any projection is attempted.
"""

from __future__ import annotations

from app.calculations.models import DataQuality, DCFParameters, DCFResult, DCFScenario

#: FCF history is considered "insufficient" below this many observations --
#: too few quarters to judge stability, so DCF confidence is capped at LOW.
MIN_FCF_HISTORY_FOR_STABILITY_CHECK = 4

#: Coefficient-of-variation threshold above which FCF history is treated as
#: volatile/unstable (reduces confidence to MEDIUM rather than HIGH).
FCF_INSTABILITY_CV_THRESHOLD = 0.75


def _project_fcf_value_per_share(
    fcf_ttm: float, shares_outstanding: float, params: DCFParameters
) -> float:
    """Discount an explicit N-year FCF projection plus a Gordon-growth
    terminal value back to present value, then convert to a per-share
    figure."""
    cash_flow = fcf_ttm
    present_value = 0.0
    for year in range(1, params.growth_years + 1):
        cash_flow *= 1 + params.initial_growth_rate
        present_value += cash_flow / ((1 + params.discount_rate) ** year)

    terminal_cash_flow = cash_flow * (1 + params.terminal_growth_rate)
    terminal_value = terminal_cash_flow / (params.discount_rate - params.terminal_growth_rate)
    present_value += terminal_value / ((1 + params.discount_rate) ** params.growth_years)

    equity_value = present_value * (1 - params.margin_of_safety)
    return equity_value / shares_outstanding


def assess_fcf_stability(fcf_history: list[float | None]) -> tuple[bool, bool]:
    """Return ``(is_unstable, is_insufficient_history)``.

    "Unstable" means any historical observation is negative or the
    coefficient of variation across the series exceeds
    ``FCF_INSTABILITY_CV_THRESHOLD``.
    """
    values = [v for v in fcf_history if v is not None]
    if len(values) < MIN_FCF_HISTORY_FOR_STABILITY_CHECK:
        return True, True
    if any(v < 0 for v in values):
        return True, False
    mean = sum(values) / len(values)
    if mean == 0:
        return True, False
    variance = sum((v - mean) ** 2 for v in values) / len(values)
    coefficient_of_variation = (variance**0.5) / abs(mean)
    return coefficient_of_variation > FCF_INSTABILITY_CV_THRESHOLD, False


def calculate_dcf(
    fcf_ttm: float | None,
    shares_outstanding: float | None,
    fcf_history: list[float | None] | None = None,
    params: DCFParameters | None = None,
) -> DCFResult:
    """Produce a per-share DCF value plus bear/base/bull scenarios, or an
    explicit ``unavailable_reason`` if the company is unsuitable for this
    model. A DCF result is never forced for a company with non-positive
    TTM free cash flow, per spec.
    """
    params = params or DCFParameters()
    errors = params.validate()
    if errors:
        return DCFResult(
            value_per_share=None,
            confidence=DataQuality.INSUFFICIENT,
            scenarios=(),
            unavailable_reason=f"invalid_dcf_parameters: {'; '.join(errors)}",
        )
    if fcf_ttm is None:
        return DCFResult(
            value_per_share=None,
            confidence=DataQuality.INSUFFICIENT,
            scenarios=(),
            unavailable_reason="missing_ttm_fcf",
        )
    if fcf_ttm <= 0:
        return DCFResult(
            value_per_share=None,
            confidence=DataQuality.INSUFFICIENT,
            scenarios=(),
            unavailable_reason="non_positive_ttm_fcf",
        )
    if shares_outstanding is None or shares_outstanding <= 0:
        return DCFResult(
            value_per_share=None,
            confidence=DataQuality.INSUFFICIENT,
            scenarios=(),
            unavailable_reason="missing_shares_outstanding",
        )

    is_unstable, is_insufficient_history = assess_fcf_stability(fcf_history or [])
    if is_insufficient_history:
        confidence = DataQuality.LOW
    elif is_unstable:
        confidence = DataQuality.MEDIUM
    else:
        confidence = DataQuality.HIGH

    value = _project_fcf_value_per_share(fcf_ttm, shares_outstanding, params)
    scenarios = calculate_dcf_sensitivity(fcf_ttm, shares_outstanding, params)
    return DCFResult(value_per_share=round(value, 2), confidence=confidence, scenarios=scenarios)


#: (growth_rate_delta, discount_rate_delta) applied to the base-case
#: parameters to produce each sensitivity scenario.
_SCENARIO_ADJUSTMENTS: dict[str, tuple[float, float]] = {
    "bear": (-0.03, 0.015),
    "base": (0.0, 0.0),
    "bull": (0.03, -0.01),
}


def calculate_dcf_sensitivity(
    fcf_ttm: float, shares_outstanding: float, params: DCFParameters
) -> tuple[DCFScenario, ...]:
    """Bear/base/bull scenarios perturbing the growth rate and discount
    rate around the supplied base-case parameters. Never implies the base
    case is "the" correct value -- all three are returned together.
    """
    scenarios: list[DCFScenario] = []
    for name, (growth_delta, discount_delta) in _SCENARIO_ADJUSTMENTS.items():
        growth_rate = max(params.initial_growth_rate + growth_delta, -0.5)
        discount_rate = max(
            params.discount_rate + discount_delta, params.terminal_growth_rate + 0.005
        )
        scenario_params = DCFParameters(
            initial_growth_rate=growth_rate,
            growth_years=params.growth_years,
            terminal_growth_rate=params.terminal_growth_rate,
            discount_rate=discount_rate,
            margin_of_safety=params.margin_of_safety,
        )
        value = _project_fcf_value_per_share(fcf_ttm, shares_outstanding, scenario_params)
        scenarios.append(
            DCFScenario(
                name=name,
                growth_rate=growth_rate,
                discount_rate=discount_rate,
                terminal_growth_rate=params.terminal_growth_rate,
                value_per_share=round(value, 2),
            )
        )
    return tuple(scenarios)
