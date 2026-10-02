"""Builds per-company valuation inputs (TTM aggregates, market context, and
the core valuation metrics) from a company's stored quarterly history and
market prices.

This is the Phase 2 analogue of ``fundamental_analysis_service``: it is the
only place that decides *which* quarters/prices feed each metric, keeping
``app.calculations.valuation`` fully generic and provider-agnostic.

Critically, every lookup here is ``as_of_date``-bounded
(``FinancialRepository.list_quarters_as_of`` /
``MarketPriceRepository.get_latest_price_as_of``) so a historical
calculation can never see a later filing, price, or estimate -- the core
no-look-ahead-bias guarantee required for backtesting.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.calculations.models import ValuationMethodologyType, ValuationMetricResult
from app.calculations.valuation.earnings_yield import calculate_earnings_yield
from app.calculations.valuation.ev_ebitda import calculate_ebitda, calculate_enterprise_value, calculate_ev_to_ebitda
from app.calculations.valuation.fcf_yield import calculate_fcf_yield
from app.calculations.valuation.forward_pe import calculate_forward_pe
from app.calculations.valuation.methodology import classify_valuation_methodology
from app.calculations.valuation.pe import calculate_pe_ratio
from app.calculations.valuation.peg import calculate_peg_ratio
from app.calculations.valuation.price_to_fcf import calculate_price_to_fcf
from app.core.logging import get_logger
from app.db.models.company import Company
from app.db.models.financial_quarter import FinancialQuarter
from app.repositories.financial_repository import FinancialRepository
from app.repositories.market_price_repository import MarketPriceRepository

logger = get_logger(__name__)

#: Number of quarters summed for a trailing-twelve-month figure.
TTM_QUARTERS = 4
#: Number of trailing quarters examined to decide whether a company has
#: been sustainedly unprofitable (feeds the EARLY_STAGE methodology flag).
SUSTAINED_LOSS_LOOKBACK_QUARTERS = 4
#: Trailing quarters of raw (non-TTM) FCF kept for DCF stability analysis.
FCF_STABILITY_HISTORY_QUARTERS = 8


@dataclass(frozen=True, slots=True)
class CompanyValuationCore:
    """Deterministic, peer-independent valuation metrics for one company as
    of one date. Computed purely from the company's own financials and
    price -- safe to compute for every company up front (in any order)
    before any peer-relative comparison is attempted.
    """

    company_id: int
    ticker: str
    as_of_date: date

    market_price: float | None
    shares_outstanding: float | None
    market_cap: float | None

    eps_diluted_ttm: float | None
    net_income_ttm: float | None
    operating_income_ttm: float | None
    fcf_ttm: float | None
    depreciation_and_amortization_ttm: float | None
    total_debt: float | None
    cash_and_equivalents: float | None
    quarterly_fcf_history: tuple[float | None, ...]

    enterprise_value: ValuationMetricResult
    ebitda_ttm: ValuationMetricResult
    pe_ratio: ValuationMetricResult
    forward_pe_ratio: ValuationMetricResult
    peg_ratio: ValuationMetricResult
    price_to_fcf: ValuationMetricResult
    ev_to_ebitda: ValuationMetricResult
    earnings_yield: ValuationMetricResult
    fcf_yield: ValuationMetricResult

    methodology: ValuationMethodologyType


def _sum_ttm(
    quarters: list[FinancialQuarter], field_name: str, ticker: str
) -> float | None:
    """Sum ``field_name`` over the most recent ``TTM_QUARTERS`` quarters.

    Missing individual quarters are logged and excluded from the sum
    (never crash the pipeline for one missing field); returns ``None`` only
    when *none* of the trailing quarters have a value for this field.
    """
    trailing = quarters[-TTM_QUARTERS:]
    if not trailing:
        return None
    values: list[float] = []
    missing = 0
    for quarter in trailing:
        raw = getattr(quarter, field_name)
        if raw is None:
            missing += 1
            continue
        values.append(float(raw))
    if not values:
        return None
    if missing:
        logger.info(
            "%s: %d/%d trailing quarters missing '%s' for TTM calculation",
            ticker,
            missing,
            len(trailing),
            field_name,
        )
    return sum(values)


def has_sustained_negative_earnings(
    quarters: list[FinancialQuarter], *, lookback: int = SUSTAINED_LOSS_LOOKBACK_QUARTERS
) -> bool:
    """True when every trailing quarter with a reported net income is
    negative (and at least one such quarter exists)."""
    trailing = quarters[-lookback:]
    net_incomes = [float(q.net_income) for q in trailing if q.net_income is not None]
    return bool(net_incomes) and all(v < 0 for v in net_incomes)


async def build_company_valuation_core(
    session: AsyncSession, company: Company, as_of_date: date
) -> CompanyValuationCore | None:
    """Assemble ``CompanyValuationCore`` for one company as of one date.

    Returns ``None`` (and logs why) when the company simply cannot be
    valued at all as of this date -- no financial history, or no market
    price -- which is treated as a per-company ingestion failure rather
    than aborting the whole run.
    """
    quarters = await FinancialRepository(session).list_quarters_as_of(company.id, as_of_date)
    if not quarters:
        logger.warning(
            "No financial history filed on or before %s for %s; skipping valuation",
            as_of_date,
            company.ticker,
        )
        return None

    price_obs = await MarketPriceRepository(session).get_latest_price_as_of(company.id, as_of_date)
    if price_obs is None:
        logger.warning(
            "No market price available on or before %s for %s; skipping valuation",
            as_of_date,
            company.ticker,
        )
        return None

    market_price = float(price_obs.close_price)
    shares_outstanding = (
        float(price_obs.shares_outstanding) if price_obs.shares_outstanding is not None else None
    )
    if price_obs.market_cap is not None:
        market_cap = float(price_obs.market_cap)
    elif shares_outstanding is not None:
        market_cap = market_price * shares_outstanding
    else:
        market_cap = None
        logger.info(
            "%s: no shares-outstanding on file as of %s; market cap / all cap-based metrics unavailable",
            company.ticker,
            as_of_date,
        )

    ticker = company.ticker
    eps_diluted_ttm = _sum_ttm(quarters, "eps_diluted", ticker)
    net_income_ttm = _sum_ttm(quarters, "net_income", ticker)
    operating_income_ttm = _sum_ttm(quarters, "operating_income", ticker)
    fcf_ttm = _sum_ttm(quarters, "free_cash_flow", ticker)
    da_ttm = _sum_ttm(quarters, "depreciation_and_amortization", ticker)

    latest = quarters[-1]
    total_debt = float(latest.total_debt) if latest.total_debt is not None else None
    cash_and_equivalents = (
        float(latest.cash_and_equivalents) if latest.cash_and_equivalents is not None else None
    )
    quarterly_fcf_history = tuple(
        float(q.free_cash_flow) if q.free_cash_flow is not None else None
        for q in quarters[-FCF_STABILITY_HISTORY_QUARTERS:]
    )

    enterprise_value = calculate_enterprise_value(market_cap, total_debt, cash_and_equivalents)
    ebitda_ttm = calculate_ebitda(operating_income_ttm, da_ttm)
    pe_ratio = calculate_pe_ratio(market_price, eps_diluted_ttm)
    # Phase 2 ships no analyst-estimate provider; forward P/E and PEG will
    # consistently return a documented null reason until one is wired in
    # (see README "Known Limitations").
    forward_pe_ratio = calculate_forward_pe(market_price, None, as_of_date=as_of_date)
    peg_ratio = calculate_peg_ratio(pe_ratio.value, None)
    price_to_fcf = calculate_price_to_fcf(market_cap, fcf_ttm)
    ev_to_ebitda = calculate_ev_to_ebitda(enterprise_value, ebitda_ttm)
    earnings_yield = calculate_earnings_yield(market_cap, net_income_ttm)
    fcf_yield = calculate_fcf_yield(market_cap, fcf_ttm)

    methodology = classify_valuation_methodology(
        industry=company.industry,
        sector=company.sector,
        has_sustained_negative_earnings=has_sustained_negative_earnings(quarters),
    )

    return CompanyValuationCore(
        company_id=company.id,
        ticker=ticker,
        as_of_date=as_of_date,
        market_price=market_price,
        shares_outstanding=shares_outstanding,
        market_cap=market_cap,
        eps_diluted_ttm=eps_diluted_ttm,
        net_income_ttm=net_income_ttm,
        operating_income_ttm=operating_income_ttm,
        fcf_ttm=fcf_ttm,
        depreciation_and_amortization_ttm=da_ttm,
        total_debt=total_debt,
        cash_and_equivalents=cash_and_equivalents,
        quarterly_fcf_history=quarterly_fcf_history,
        enterprise_value=enterprise_value,
        ebitda_ttm=ebitda_ttm,
        pe_ratio=pe_ratio,
        forward_pe_ratio=forward_pe_ratio,
        peg_ratio=peg_ratio,
        price_to_fcf=price_to_fcf,
        ev_to_ebitda=ev_to_ebitda,
        earnings_yield=earnings_yield,
        fcf_yield=fcf_yield,
        methodology=methodology,
    )
