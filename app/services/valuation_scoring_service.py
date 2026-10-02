"""Peer-relative assembly, deterministic scoring, and persistence of
``ValuationSnapshot`` rows.

This is the Phase 2 analogue of ``scoring_service``: it takes the
peer-independent :class:`~app.services.valuation_service.CompanyValuationCore`
objects (one per company, produced by ``valuation_service``) and layers on
everything that *does* depend on other companies or on history --
peer-group medians, historical percentiles, composite fair value, DCF, and
the final 0-100 Valuation Score -- before persisting an insert-only
snapshot row.

Two-pass design (see ``calculate_all_valuations``): every company's
peer-independent core metrics are computed first and held in memory, and
only then is each company's peer-relative comparison resolved against that
same in-memory map. This avoids depending on other companies having already
been (re)valued and persisted in the current run.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.calculations.models import (
    DataQuality,
    DCFParameters,
    ValuationInputs,
    ValuationSnapshotInput,
)
from app.calculations.valuation.data_quality import assess_data_quality, calculate_valuation_confidence
from app.calculations.valuation.fair_value import (
    calculate_historical_multiple_fair_value,
    calculate_margin_of_safety,
    calculate_peer_multiple_fair_value,
    combine_fair_value_methods,
)
from app.calculations.valuation.historical_percentile import (
    calculate_historical_percentile,
    summarize_historical_distribution,
)
from app.calculations.valuation.intrinsic_value import assess_fcf_stability, calculate_dcf
from app.calculations.valuation.peer_comparison import compare_to_peers
from app.calculations.valuation.scoring import calculate_valuation_score
from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.db.models.company import Company
from app.db.models.company_peer import PeerRelationshipType
from app.db.session import AsyncSessionLocal
from app.repositories.company_repository import CompanyRepository
from app.repositories.peer_repository import PeerRepository
from app.repositories.valuation_repository import ValuationRepository
from app.services.common import CompanyProcessingStatus, IngestionSummary
from app.services.valuation_service import CompanyValuationCore, build_company_valuation_core

logger = get_logger(__name__)


def _ev_ebitda_implied_value_per_share(
    ebitda_ttm: float | None,
    ev_ebitda_multiple: float | None,
    *,
    total_debt: float | None,
    cash_and_equivalents: float | None,
    shares_outstanding: float | None,
) -> float | None:
    """Back out an implied per-share equity value from an EV/EBITDA
    multiple: ``implied EV = EBITDA x multiple``, then
    ``equity value = implied EV - debt + cash``.

    Returns ``None`` for any missing/non-positive input, or when the
    implied equity value is non-positive (not a meaningful fair-value
    estimate).
    """
    if ebitda_ttm is None or ebitda_ttm <= 0:
        return None
    if ev_ebitda_multiple is None or ev_ebitda_multiple <= 0:
        return None
    if shares_outstanding is None or shares_outstanding <= 0:
        return None
    implied_ev = ebitda_ttm * ev_ebitda_multiple
    implied_equity_value = implied_ev - (total_debt or 0.0) + (cash_and_equivalents or 0.0)
    if implied_equity_value <= 0:
        return None
    return implied_equity_value / shares_outstanding


def _peer_metric_values(
    peer_ids: list[int], peer_core_map: dict[int, CompanyValuationCore], attr: str
) -> list[float | None]:
    values: list[float | None] = []
    for peer_id in peer_ids:
        peer_core = peer_core_map.get(peer_id)
        if peer_core is None:
            continue
        metric_result = getattr(peer_core, attr)
        values.append(metric_result.value)
    return values


async def assemble_valuation_snapshot_input(
    session: AsyncSession,
    company: Company,
    core: CompanyValuationCore,
    peer_core_map: dict[int, CompanyValuationCore],
    settings: Settings,
) -> ValuationSnapshotInput:
    """Resolve peer/historical context for ``core`` and produce the fully
    assembled, persistence-ready :class:`ValuationSnapshotInput`."""
    peer_repo = PeerRepository(session)
    industry_peer_ids = await peer_repo.list_peer_company_ids(
        company.id, relationship_type=PeerRelationshipType.INDUSTRY
    )
    sector_peer_ids = await peer_repo.list_peer_company_ids(
        company.id, relationship_type=PeerRelationshipType.SECTOR
    )

    min_peer_sample = settings.valuation_min_peer_sample
    industry_pe = compare_to_peers(
        core.pe_ratio.value, _peer_metric_values(industry_peer_ids, peer_core_map, "pe_ratio"),
        min_sample=min_peer_sample,
    )
    sector_pe = compare_to_peers(
        core.pe_ratio.value, _peer_metric_values(sector_peer_ids, peer_core_map, "pe_ratio"),
        min_sample=min_peer_sample,
    )
    industry_pfcf = compare_to_peers(
        core.price_to_fcf.value,
        _peer_metric_values(industry_peer_ids, peer_core_map, "price_to_fcf"),
        min_sample=min_peer_sample,
    )
    sector_pfcf = compare_to_peers(
        core.price_to_fcf.value,
        _peer_metric_values(sector_peer_ids, peer_core_map, "price_to_fcf"),
        min_sample=min_peer_sample,
    )
    industry_ev = compare_to_peers(
        core.ev_to_ebitda.value,
        _peer_metric_values(industry_peer_ids, peer_core_map, "ev_to_ebitda"),
        min_sample=min_peer_sample,
    )
    sector_ev = compare_to_peers(
        core.ev_to_ebitda.value,
        _peer_metric_values(sector_peer_ids, peer_core_map, "ev_to_ebitda"),
        min_sample=min_peer_sample,
    )

    # Industry-preferred, sector-fallback: only used when industry alone
    # could not produce a median (e.g. too few industry peers).
    preferred_pe_peer = industry_pe if industry_pe.peer_median is not None else sector_pe
    preferred_pfcf_peer = industry_pfcf if industry_pfcf.peer_median is not None else sector_pfcf
    preferred_ev_peer = industry_ev if industry_ev.peer_median is not None else sector_ev

    valuation_repo = ValuationRepository(session)
    window_years = settings.valuation_historical_window_years
    min_observations = settings.valuation_min_historical_observations
    historical_pe_values = await valuation_repo.list_historical_metric_values(
        company.id, "pe_ratio", as_of_date=core.as_of_date, window_years=window_years
    )
    historical_pfcf_values = await valuation_repo.list_historical_metric_values(
        company.id, "price_to_fcf", as_of_date=core.as_of_date, window_years=window_years
    )
    historical_ev_values = await valuation_repo.list_historical_metric_values(
        company.id, "ev_to_ebitda", as_of_date=core.as_of_date, window_years=window_years
    )

    pe_percentile = calculate_historical_percentile(
        core.pe_ratio.value, historical_pe_values, min_observations=min_observations
    )
    pfcf_percentile = calculate_historical_percentile(
        core.price_to_fcf.value, historical_pfcf_values, min_observations=min_observations
    )
    ev_percentile = calculate_historical_percentile(
        core.ev_to_ebitda.value, historical_ev_values, min_observations=min_observations
    )
    historical_sample_size = max(
        len(historical_pe_values), len(historical_pfcf_values), len(historical_ev_values)
    )

    pe_distribution = summarize_historical_distribution(
        historical_pe_values, min_observations=min_observations
    )
    pfcf_distribution = summarize_historical_distribution(
        historical_pfcf_values, min_observations=min_observations
    )

    fcf_per_share = (
        core.fcf_ttm / core.shares_outstanding
        if core.fcf_ttm is not None and core.shares_outstanding
        else None
    )

    historical_pe_fv = calculate_historical_multiple_fair_value(
        core.eps_diluted_ttm, pe_distribution.median
    )
    peer_pe_fv = calculate_peer_multiple_fair_value(core.eps_diluted_ttm, preferred_pe_peer.peer_median)
    historical_pfcf_fv = calculate_historical_multiple_fair_value(
        fcf_per_share, pfcf_distribution.median
    )
    peer_pfcf_fv = calculate_peer_multiple_fair_value(fcf_per_share, preferred_pfcf_peer.peer_median)
    ev_ebitda_fv = _ev_ebitda_implied_value_per_share(
        core.ebitda_ttm.value,
        preferred_ev_peer.peer_median,
        total_debt=core.total_debt,
        cash_and_equivalents=core.cash_and_equivalents,
        shares_outstanding=core.shares_outstanding,
    )

    dcf_params = DCFParameters(
        initial_growth_rate=settings.dcf_initial_growth_rate,
        growth_years=settings.dcf_growth_years,
        terminal_growth_rate=settings.dcf_terminal_growth_rate,
        discount_rate=settings.dcf_discount_rate,
        margin_of_safety=settings.dcf_margin_of_safety,
    )
    dcf_result = calculate_dcf(
        core.fcf_ttm, core.shares_outstanding, list(core.quarterly_fcf_history), dcf_params
    )

    fair_value = combine_fair_value_methods(
        {
            "historical_pe": historical_pe_fv,
            "peer_pe": peer_pe_fv,
            "historical_price_to_fcf": historical_pfcf_fv,
            "peer_price_to_fcf": peer_pfcf_fv,
            "ev_ebitda": ev_ebitda_fv,
            "dcf": dcf_result.value_per_share,
        }
    )
    margin_of_safety = calculate_margin_of_safety(core.market_price, fair_value)

    valid_metric_count = sum(
        1
        for metric in (
            core.pe_ratio,
            core.forward_pe_ratio,
            core.peg_ratio,
            core.price_to_fcf,
            core.ev_to_ebitda,
            core.earnings_yield,
            core.fcf_yield,
        )
        if metric.is_valid
    )
    is_unstable, _is_insufficient = assess_fcf_stability(list(core.quarterly_fcf_history))
    peer_sample_for_quality = max(len(industry_peer_ids), len(sector_peer_ids))
    quality = assess_data_quality(
        has_market_price=core.market_price is not None,
        valid_metric_count=valid_metric_count,
        historical_sample_size=historical_sample_size,
        peer_sample_size=peer_sample_for_quality,
        fcf_is_stable=not is_unstable,
    )
    confidence = calculate_valuation_confidence(
        quality,
        valid_metric_count=valid_metric_count,
        historical_sample_size=historical_sample_size,
        peer_sample_size=peer_sample_for_quality,
    )

    logger.info(
        "%s valuation inputs: valid_metrics=%d historical_sample=%d peer_sample(ind/sec)=%d/%d "
        "quality=%s confidence=%.1f",
        company.ticker,
        valid_metric_count,
        historical_sample_size,
        len(industry_peer_ids),
        len(sector_peer_ids),
        quality.value,
        confidence,
    )

    inputs = ValuationInputs(
        as_of_date=core.as_of_date,
        methodology=core.methodology,
        market_price=core.market_price,
        market_cap=core.market_cap,
        enterprise_value=core.enterprise_value.value,
        pe_ratio=core.pe_ratio,
        forward_pe_ratio=core.forward_pe_ratio,
        peg_ratio=core.peg_ratio,
        price_to_fcf=core.price_to_fcf,
        ev_to_ebitda=core.ev_to_ebitda,
        earnings_yield=core.earnings_yield,
        fcf_yield=core.fcf_yield,
        pe_historical_percentile=pe_percentile,
        price_to_fcf_historical_percentile=pfcf_percentile,
        ev_ebitda_historical_percentile=ev_percentile,
        historical_sample_size=historical_sample_size,
        pe_peer=preferred_pe_peer,
        price_to_fcf_peer=preferred_pfcf_peer,
        ev_ebitda_peer=preferred_ev_peer,
        fair_value=fair_value,
        margin_of_safety=margin_of_safety,
        data_quality=quality,
        valuation_confidence_score=confidence,
    )
    score_result = calculate_valuation_score(inputs)

    return ValuationSnapshotInput(
        valuation_date=core.as_of_date,
        score=score_result,
        dcf=dcf_result,
        sector_median_pe=sector_pe.peer_median,
        industry_median_pe=industry_pe.peer_median,
        sector_median_price_to_fcf=sector_pfcf.peer_median,
        industry_median_price_to_fcf=industry_pfcf.peer_median,
        sector_median_ev_ebitda=sector_ev.peer_median,
        industry_median_ev_ebitda=industry_ev.peer_median,
        sector_peer_sample_size=len(sector_peer_ids),
        industry_peer_sample_size=len(industry_peer_ids),
    )


async def calculate_all_valuations(
    *, as_of_date: date | None = None, settings: Settings | None = None
) -> IngestionSummary:
    """Two-pass valuation run across every active NYSE company.

    Pass 1 computes each company's peer-independent
    ``CompanyValuationCore`` (bounded concurrency, one DB session per
    company). Pass 2 resolves peer/historical context against the
    in-memory core map, scores, and persists -- so peer comparisons never
    depend on database-read staleness or company processing order.
    """
    settings = settings or get_settings()
    as_of_date = as_of_date or date.today()
    summary = IngestionSummary()

    async with AsyncSessionLocal() as session:
        companies = await CompanyRepository(session).list_all_active(exchange="NYSE")

    # Unlike the Phase 1 sync jobs, this job makes no outbound HTTP calls --
    # every input was already synced locally -- so there is no I/O-bound
    # work to overlap. Processing is therefore sequential (one session at a
    # time per pass) rather than concurrent, which keeps the two-pass
    # ordering simple to reason about and avoids any risk of concurrent
    # writes against a shared DB connection stepping on each other.
    core_map: dict[int, CompanyValuationCore] = {}
    for company in companies:
        async with AsyncSessionLocal() as session:
            core = await build_company_valuation_core(session, company, as_of_date)
        if core is not None:
            core_map[company.id] = core

    for company in companies:
        core = core_map.get(company.id)
        if core is None:
            summary.record(CompanyProcessingStatus.FAILED)
            continue

        async with AsyncSessionLocal() as session:
            try:
                snapshot_input = await assemble_valuation_snapshot_input(
                    session, company, core, core_map, settings
                )
                await ValuationRepository(session).insert_snapshot(company.id, snapshot_input)
                await session.commit()
            except Exception:
                logger.exception("Valuation calculation failed for %s", company.ticker)
                summary.record(CompanyProcessingStatus.FAILED)
                continue

        quality = snapshot_input.score.inputs.data_quality
        if quality in (DataQuality.HIGH, DataQuality.MEDIUM):
            summary.record(CompanyProcessingStatus.SUCCESS)
        else:
            summary.record(CompanyProcessingStatus.PARTIAL)

    logger.info("Valuation calculation summary (as_of=%s):\n%s", as_of_date, summary.as_report())
    return summary

