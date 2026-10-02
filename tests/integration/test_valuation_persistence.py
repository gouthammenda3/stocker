"""Integration tests for Phase 2 persistence semantics: upsert-by-date on
market prices, delete-then-reinsert on peer groups, and insert-only
history (plus as_of_date-aware lookups) on valuation snapshots.
"""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select

from app.calculations.models import (
    DataQuality,
    DCFResult,
    DCFScenario,
    FairValueEstimate,
    FairValueMethodResult,
    MarginOfSafetyResult,
    PeerComparisonResult,
    ValuationInputs,
    ValuationMetricResult,
    ValuationMethodologyType,
    ValuationScoreResult,
    ValuationSnapshotInput,
)
from app.clients.base import NormalizedCompany
from app.db.models.company_peer import PeerRelationshipType
from app.db.models.valuation_snapshot import ValuationSnapshot
from app.repositories.company_repository import CompanyRepository
from app.repositories.market_price_repository import MarketPriceRepository
from app.repositories.peer_repository import PeerRepository
from app.repositories.valuation_repository import ValuationRepository


def _normalized_company(ticker: str) -> NormalizedCompany:
    return NormalizedCompany(
        ticker=ticker,
        company_name=f"{ticker} Corp",
        exchange="NYSE",
        cik="0000012345",
        sector="Technology",
        industry="Software",
        active=True,
    )


async def _make_companies(db_session, *tickers: str) -> dict[str, int]:
    repo = CompanyRepository(db_session)
    ids: dict[str, int] = {}
    for ticker in tickers:
        company, _ = await repo.upsert(_normalized_company(ticker))
        ids[ticker] = company.id
    await db_session.commit()
    return ids


# ---------------------------------------------------------------------------
# MarketPriceRepository
# ---------------------------------------------------------------------------


async def test_market_price_upsert_updates_same_date_in_place(db_session):
    ids = await _make_companies(db_session, "AAA")
    repo = MarketPriceRepository(db_session)

    record, created = await repo.upsert_price(
        ids["AAA"], date(2024, 1, 2), close_price=100.0, shares_outstanding=1000.0, source="stooq"
    )
    assert created is True

    updated, created_again = await repo.upsert_price(
        ids["AAA"], date(2024, 1, 2), close_price=105.0, shares_outstanding=1000.0, source="stooq"
    )
    assert created_again is False
    assert updated.id == record.id
    await db_session.commit()

    assert len(await repo.list_prices(ids["AAA"])) == 1
    stored = await repo.get_price_on_date(ids["AAA"], date(2024, 1, 2))
    assert float(stored.close_price) == 105.0


async def test_market_price_get_latest_as_of_never_looks_ahead(db_session):
    ids = await _make_companies(db_session, "AAA")
    repo = MarketPriceRepository(db_session)

    await repo.upsert_price(ids["AAA"], date(2024, 1, 2), close_price=100.0)
    await repo.upsert_price(ids["AAA"], date(2024, 2, 1), close_price=110.0)
    await repo.upsert_price(ids["AAA"], date(2024, 3, 1), close_price=120.0)
    await db_session.commit()

    as_of = await repo.get_latest_price_as_of(ids["AAA"], date(2024, 2, 15))
    assert float(as_of.close_price) == 110.0  # not the later $120 price

    too_early = await repo.get_latest_price_as_of(ids["AAA"], date(2023, 12, 1))
    assert too_early is None


# ---------------------------------------------------------------------------
# PeerRepository
# ---------------------------------------------------------------------------


async def test_peer_replace_deletes_prior_group_and_excludes_self(db_session):
    ids = await _make_companies(db_session, "AAA", "BBB", "CCC", "DDD")
    repo = PeerRepository(db_session)

    await repo.replace_peers(
        ids["AAA"],
        [ids["BBB"], ids["CCC"]],
        relationship_type=PeerRelationshipType.INDUSTRY,
    )
    await db_session.commit()
    assert sorted(await repo.list_peer_company_ids(ids["AAA"], relationship_type=PeerRelationshipType.INDUSTRY)) == sorted(
        [ids["BBB"], ids["CCC"]]
    )

    # Recompute replaces the prior set entirely, and self-references are
    # silently dropped rather than stored.
    await repo.replace_peers(
        ids["AAA"],
        [ids["DDD"], ids["AAA"]],
        relationship_type=PeerRelationshipType.INDUSTRY,
    )
    await db_session.commit()
    remaining = await repo.list_peer_company_ids(ids["AAA"], relationship_type=PeerRelationshipType.INDUSTRY)
    assert remaining == [ids["DDD"]]


async def test_peer_replace_scopes_by_relationship_type_independently(db_session):
    ids = await _make_companies(db_session, "AAA", "BBB", "CCC")
    repo = PeerRepository(db_session)

    await repo.replace_peers(
        ids["AAA"], [ids["BBB"]], relationship_type=PeerRelationshipType.INDUSTRY
    )
    await repo.replace_peers(
        ids["AAA"], [ids["CCC"]], relationship_type=PeerRelationshipType.SECTOR
    )
    await db_session.commit()

    industry_peers = await repo.list_peers(ids["AAA"], relationship_type=PeerRelationshipType.INDUSTRY)
    sector_peers = await repo.list_peers(ids["AAA"], relationship_type=PeerRelationshipType.SECTOR)
    assert [p.peer_company_id for p in industry_peers] == [ids["BBB"]]
    assert [p.peer_company_id for p in sector_peers] == [ids["CCC"]]


# ---------------------------------------------------------------------------
# ValuationRepository
# ---------------------------------------------------------------------------


def _valuation_snapshot_input(valuation_date: date, score: float) -> ValuationSnapshotInput:
    pe = ValuationMetricResult(value=18.0)
    inputs = ValuationInputs(
        as_of_date=valuation_date,
        methodology=ValuationMethodologyType.STANDARD,
        market_price=92.0,
        market_cap=9_200_000.0,
        enterprise_value=9_500_000.0,
        pe_ratio=pe,
        forward_pe_ratio=ValuationMetricResult(value=None, reason="no_estimate_available"),
        peg_ratio=ValuationMetricResult(value=None, reason="no_growth_estimate"),
        price_to_fcf=ValuationMetricResult(value=14.6),
        ev_to_ebitda=ValuationMetricResult(value=10.4),
        earnings_yield=ValuationMetricResult(value=0.055),
        fcf_yield=ValuationMetricResult(value=0.062),
        pe_historical_percentile=19.0,
        price_to_fcf_historical_percentile=22.0,
        ev_ebitda_historical_percentile=25.0,
        historical_sample_size=16,
        pe_peer=PeerComparisonResult(
            company_value=18.0, peer_median=24.7, peer_sample_size=6, relative_discount=-0.27
        ),
        price_to_fcf_peer=PeerComparisonResult(
            company_value=14.6, peer_median=21.2, peer_sample_size=6, relative_discount=-0.31
        ),
        ev_ebitda_peer=PeerComparisonResult(
            company_value=10.4, peer_median=15.1, peer_sample_size=6, relative_discount=-0.31
        ),
        fair_value=FairValueEstimate(
            low=101.0,
            base=118.0,
            high=137.0,
            methods=(
                FairValueMethodResult(method="historical_pe", value=120.0, weight=0.25, is_valid=True),
                FairValueMethodResult(method="dcf", value=None, weight=0.0, is_valid=False, reason="insufficient_fcf_history"),
            ),
        ),
        margin_of_safety=MarginOfSafetyResult(
            market_price=92.0,
            fair_value_low=101.0,
            fair_value_base=118.0,
            fair_value_high=137.0,
            margin_of_safety_low=0.089,
            margin_of_safety_base=0.220,
            margin_of_safety_high=0.328,
        ),
        data_quality=DataQuality.HIGH,
        valuation_confidence_score=87.0,
    )
    score_result = ValuationScoreResult(
        historical_valuation_score=22.0,
        peer_valuation_score=17.0,
        cashflow_valuation_score=17.0,
        earnings_valuation_score=13.0,
        intrinsic_value_score=17.0,
        valuation_score=score,
        inputs=inputs,
    )
    dcf = DCFResult(
        value_per_share=None,
        confidence=DataQuality.INSUFFICIENT,
        scenarios=(
            DCFScenario(name="bear", growth_rate=0.03, discount_rate=0.1, terminal_growth_rate=0.02, value_per_share=82.0),
        ),
        unavailable_reason="insufficient_fcf_history",
    )
    return ValuationSnapshotInput(
        valuation_date=valuation_date,
        score=score_result,
        dcf=dcf,
        sector_median_pe=26.0,
        industry_median_pe=24.7,
        sector_median_price_to_fcf=22.0,
        industry_median_price_to_fcf=21.2,
        sector_median_ev_ebitda=16.0,
        industry_median_ev_ebitda=15.1,
        sector_peer_sample_size=8,
        industry_peer_sample_size=6,
    )


async def test_valuation_snapshot_insert_never_overwrites_history(db_session):
    ids = await _make_companies(db_session, "XYZ")
    repo = ValuationRepository(db_session)

    await repo.insert_snapshot(ids["XYZ"], _valuation_snapshot_input(date(2024, 1, 1), 70.0))
    await repo.insert_snapshot(ids["XYZ"], _valuation_snapshot_input(date(2024, 4, 1), 86.0))
    await db_session.commit()

    latest = await repo.get_latest_for_company(ids["XYZ"])
    assert latest.valuation_score == 86.0
    assert latest.valuation_date == date(2024, 4, 1)

    all_snapshots = (await db_session.execute(select(ValuationSnapshot))).scalars().all()
    assert len(all_snapshots) == 2
    # Fully auditable: nullable metric + its reason persisted together.
    assert float(all_snapshots[0].price_to_fcf) == 14.6
    assert all_snapshots[0].forward_pe_ratio is None
    assert all_snapshots[0].forward_pe_ratio_reason == "no_estimate_available"
    assert all_snapshots[0].fair_value_methods_detail[0]["method"] == "historical_pe"
    assert all_snapshots[0].dcf_scenarios_detail[0]["name"] == "bear"


async def test_valuation_snapshot_as_of_lookup_respects_cutoff(db_session):
    ids = await _make_companies(db_session, "XYZ")
    repo = ValuationRepository(db_session)

    await repo.insert_snapshot(ids["XYZ"], _valuation_snapshot_input(date(2024, 1, 1), 70.0))
    await repo.insert_snapshot(ids["XYZ"], _valuation_snapshot_input(date(2024, 4, 1), 86.0))
    await db_session.commit()

    as_of = await repo.get_latest_as_of(ids["XYZ"], date(2024, 2, 1))
    assert as_of.valuation_score == 70.0  # the later, higher score does not leak backwards

    none_before_any = await repo.get_latest_as_of(ids["XYZ"], date(2023, 1, 1))
    assert none_before_any is None


async def test_valuation_historical_metric_values_filters_window(db_session):
    ids = await _make_companies(db_session, "XYZ")
    repo = ValuationRepository(db_session)

    await repo.insert_snapshot(ids["XYZ"], _valuation_snapshot_input(date(2018, 1, 1), 50.0))
    await repo.insert_snapshot(ids["XYZ"], _valuation_snapshot_input(date(2022, 1, 1), 60.0))
    await repo.insert_snapshot(ids["XYZ"], _valuation_snapshot_input(date(2023, 1, 1), 70.0))
    await db_session.commit()

    values = await repo.list_historical_metric_values(
        ids["XYZ"], "pe_ratio", as_of_date=date(2024, 1, 1), window_years=5
    )
    # 2018 snapshot falls outside the 5-year lookback window from 2024-01-01.
    assert len(values) == 2

    with pytest.raises(ValueError):
        await repo.list_historical_metric_values(
            ids["XYZ"], "not_a_real_metric", as_of_date=date(2024, 1, 1), window_years=5
        )


async def test_valuation_list_latest_snapshots_filters_and_orders_by_score(db_session):
    ids = await _make_companies(db_session, "AAA", "BBB")
    repo = ValuationRepository(db_session)

    await repo.insert_snapshot(ids["AAA"], _valuation_snapshot_input(date(2024, 1, 1), 60.0))
    await repo.insert_snapshot(ids["AAA"], _valuation_snapshot_input(date(2024, 4, 1), 90.0))
    await repo.insert_snapshot(ids["BBB"], _valuation_snapshot_input(date(2024, 2, 1), 50.0))
    await db_session.commit()

    top = await repo.list_latest_snapshots(min_score=70.0)
    assert len(top) == 1
    assert top[0].company_id == ids["AAA"]
    assert top[0].valuation_score == 90.0

    everyone = await repo.list_latest_snapshots()
    assert len(everyone) == 2
