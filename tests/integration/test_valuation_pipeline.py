"""End-to-end integration test for the Phase 2 valuation pipeline:
peer-group computation -> valuation calculation -> persistence, chained
exactly as the CLI jobs run them. No live network access: companies'
sector/industry are pre-populated directly (so peer-group enrichment is a
no-op) and all financial/price data is inserted directly via the
repositories rather than fetched from SEC/a price vendor.
"""

from __future__ import annotations

from datetime import date

from app.calculations.cashflow import calculate_fcf
from app.calculations.models import QuarterlyFinancials
from app.clients.base import NormalizedCompany
from app.db.models.valuation_snapshot import ValuationSnapshot
from app.repositories.company_repository import CompanyRepository
from app.repositories.financial_repository import FinancialRepository
from app.repositories.market_price_repository import MarketPriceRepository
from app.services.peer_service import calculate_all_peer_groups
from app.services.valuation_scoring_service import calculate_all_valuations

AS_OF_DATE = date(2024, 6, 30)


def _quarter(fiscal_year: int, fiscal_quarter: int) -> QuarterlyFinancials:
    month = 3 * fiscal_quarter
    return QuarterlyFinancials(
        fiscal_year=fiscal_year,
        fiscal_quarter=fiscal_quarter,
        period_end_date=date(fiscal_year, month, 28),
        filing_date=date(fiscal_year, month, 28),
        revenue=1_000_000.0,
        gross_profit=700_000.0,
        operating_income=300_000.0,
        net_income=200_000.0,
        eps_diluted=0.5,
        operating_cash_flow=250_000.0,
        capital_expenditures=-50_000.0,
        cash_and_equivalents=1_000_000.0,
        total_assets=5_000_000.0,
        total_debt=500_000.0,
        shareholders_equity=2_000_000.0,
        depreciation_and_amortization=50_000.0,
    )


async def _seed_company(session, ticker: str, price: float) -> int:
    company_repo = CompanyRepository(session)
    company, _ = await company_repo.upsert(
        NormalizedCompany(
            ticker=ticker,
            company_name=f"{ticker} Corp",
            exchange="NYSE",
            cik=f"000000{abs(hash(ticker)) % 10000:04d}",
            sector="Technology",
            industry="Software",
            active=True,
        )
    )
    await session.flush()

    fin_repo = FinancialRepository(session)
    for year in (2021, 2022, 2023):
        for q in (1, 2, 3, 4):
            quarter = _quarter(year, q)
            fcf = calculate_fcf(quarter.operating_cash_flow, quarter.capital_expenditures)
            await fin_repo.upsert_quarter(company.id, quarter, free_cash_flow=fcf)

    price_repo = MarketPriceRepository(session)
    await price_repo.upsert_price(
        company.id,
        AS_OF_DATE,
        close_price=price,
        shares_outstanding=4_000_000.0,
        source="test-fixture",
        split_adjusted=True,
    )
    await session.commit()
    return company.id


async def test_valuation_pipeline_scores_cheaper_company_higher(
    patched_session_local, session_factory
):
    async with session_factory() as session:
        cheap_id = await _seed_company(session, "CHEAP", price=20.0)
        mid_id = await _seed_company(session, "MID", price=40.0)
        mid2_id = await _seed_company(session, "MID2", price=50.0)
        expensive_id = await _seed_company(session, "EXPENSIVE", price=60.0)

    peer_summary = await calculate_all_peer_groups()
    assert peer_summary.companies_considered == 4
    assert peer_summary.industry_groups == 1  # all four share "Software"
    assert peer_summary.sector_groups == 1

    valuation_summary = await calculate_all_valuations(as_of_date=AS_OF_DATE)
    assert valuation_summary.attempted == 4
    assert valuation_summary.failed == 0

    async with session_factory() as session:
        from sqlalchemy import select

        rows = (await session.execute(select(ValuationSnapshot))).scalars().all()
        by_company = {row.company_id: row for row in rows}

    assert set(by_company) == {cheap_id, mid_id, mid2_id, expensive_id}

    cheap = by_company[cheap_id]
    expensive = by_company[expensive_id]

    # Lower price (cheaper multiples) must score higher: a higher Valuation
    # Score means "appears cheaper", per the scoring philosophy.
    assert cheap.valuation_score > expensive.valuation_score
    assert float(cheap.pe_ratio) < float(expensive.pe_ratio)

    # Peer-relative metrics are fully populated with a 4-company group.
    assert cheap.industry_median_pe is not None
    assert cheap.industry_peer_sample_size == 3  # the other three companies
    assert cheap.sector_peer_sample_size == 3

    # Fully auditable: every snapshot records calculation version and
    # per-method fair-value detail.
    assert cheap.calculation_version == "1.0.0"
    assert cheap.fair_value_methods_detail
    assert cheap.valuation_methodology_type == "STANDARD"
    assert cheap.data_quality in {"HIGH", "MEDIUM", "LOW", "INSUFFICIENT"}


async def test_valuation_as_of_date_never_sees_future_price_or_filings(
    patched_session_local, session_factory
):
    async with session_factory() as session:
        company_id = await _seed_company(session, "BACKTEST", price=25.0)

        # A later price that must not leak into a historical calculation.
        price_repo = MarketPriceRepository(session)
        await price_repo.upsert_price(
            company_id, date(2024, 12, 31), close_price=999.0, shares_outstanding=4_000_000.0
        )
        await session.commit()

    await calculate_all_peer_groups()
    await calculate_all_valuations(as_of_date=AS_OF_DATE)

    async with session_factory() as session:
        from sqlalchemy import select

        row = (
            await session.execute(
                select(ValuationSnapshot).where(ValuationSnapshot.company_id == company_id)
            )
        ).scalar_one()

    assert float(row.market_price) == 25.0  # not the future $999 price
    assert row.valuation_date == AS_OF_DATE
