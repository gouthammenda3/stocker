"""Transforms a company's raw quarterly history into the aggregated,
pre-computed metrics (``FundamentalInputs``) consumed by the scoring layer.

This module is the only place that decides *which* quarters feed each
metric (e.g. "latest" vs. "four quarters ago" for YoY comparisons),
keeping ``app.calculations`` fully generic and ``app.calculations.scoring``
fully decoupled from quarter-count bookkeeping.
"""

from __future__ import annotations

from app.calculations.cashflow import calculate_fcf_result, classify_fcf_trend, fcf_growth_yoy
from app.calculations.growth import revenue_growth_trend, yoy_growth, yoy_growth_series
from app.calculations.leverage import calculate_leverage
from app.calculations.margins import margin_change, margin_trend, operating_margin
from app.calculations.models import FundamentalInputs
from app.calculations.profitability import calculate_roic, eps_growth, eps_growth_trend
from app.db.models.financial_quarter import FinancialQuarter

#: Index offset for a "year ago" comparison in an ascending quarterly list.
_YOY_OFFSET = 4


def _f(value: object) -> float | None:
    return float(value) if value is not None else None  # type: ignore[arg-type]


def build_fundamental_inputs(quarters: list[FinancialQuarter]) -> FundamentalInputs | None:
    """Build the scoring inputs from a company's quarters.

    ``quarters`` must already be ordered ascending (oldest -> newest), as
    returned by ``FinancialRepository.list_quarters``. Returns ``None`` only
    when there is no data at all to work with.
    """
    if not quarters:
        return None

    revenues = [_f(q.revenue) for q in quarters]
    latest = quarters[-1]
    prior_year = quarters[-1 - _YOY_OFFSET] if len(quarters) > _YOY_OFFSET else None

    revenue_growth = yoy_growth(_f(latest.revenue), _f(prior_year.revenue) if prior_year else None)
    rev_trend = revenue_growth_trend(yoy_growth_series(revenues))

    margins = [operating_margin(_f(q.operating_income), _f(q.revenue)) for q in quarters]
    current_margin = margins[-1]
    prior_year_margin = margins[-1 - _YOY_OFFSET] if len(margins) > _YOY_OFFSET else None
    margin_delta = margin_change(current_margin, prior_year_margin)
    op_margin_trend = margin_trend(margins)

    fcf_results = [
        calculate_fcf_result(_f(q.operating_cash_flow), _f(q.capital_expenditures), _f(q.revenue))
        for q in quarters
    ]
    fcf_levels = [r.free_cash_flow for r in fcf_results]
    latest_fcf = fcf_results[-1]
    prior_year_fcf = fcf_levels[-1 - _YOY_OFFSET] if len(fcf_levels) > _YOY_OFFSET else None
    fcf_yoy = fcf_growth_yoy(latest_fcf.free_cash_flow, prior_year_fcf)
    fcf_pattern = classify_fcf_trend(fcf_levels)

    eps_values = [_f(q.eps_diluted) for q in quarters]
    prior_year_eps = eps_values[-1 - _YOY_OFFSET] if len(eps_values) > _YOY_OFFSET else None
    eps_result = eps_growth(eps_values[-1], prior_year_eps)
    eps_trend = eps_growth_trend(eps_values)

    roic = calculate_roic(
        operating_income=_f(latest.operating_income),
        total_debt=_f(latest.total_debt),
        shareholders_equity=_f(latest.shareholders_equity),
        cash_and_equivalents=_f(latest.cash_and_equivalents),
    )

    leverage = calculate_leverage(
        total_debt=_f(latest.total_debt),
        shareholders_equity=_f(latest.shareholders_equity),
        total_assets=_f(latest.total_assets),
    )

    return FundamentalInputs(
        quarters_available=len(quarters),
        revenue_growth_yoy=revenue_growth,
        revenue_growth_trend=rev_trend,
        operating_margin=current_margin,
        operating_margin_change=margin_delta,
        operating_margin_trend=op_margin_trend,
        fcf_latest=latest_fcf.free_cash_flow,
        fcf_margin=latest_fcf.fcf_margin,
        fcf_growth_yoy=fcf_yoy,
        fcf_pattern=fcf_pattern,
        eps_growth_yoy=eps_result.growth,
        eps_transition=eps_result.transition,
        eps_growth_trend=eps_trend,
        roic=roic,
        leverage=leverage,
        cash_and_equivalents=_f(latest.cash_and_equivalents),
        total_debt=_f(latest.total_debt),
        total_assets=_f(latest.total_assets),
    )
