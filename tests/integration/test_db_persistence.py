"""Integration tests for DB persistence semantics: soft-delete on
companies, upsert-per-period on financial quarters (with its uniqueness
constraint), and insert-only history on fundamental scores.
"""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.calculations.models import (
    EPSTransition,
    FCFPattern,
    FundamentalInputs,
    FundamentalScoreResult,
    LeverageResult,
    QuarterlyFinancials,
    TrendDirection,
)
from app.clients.base import NormalizedCompany
from app.db.models.financial_quarter import FinancialQuarter
from app.db.models.fundamental_score import FundamentalScore
from app.repositories.company_repository import CompanyRepository
from app.repositories.financial_repository import FinancialRepository
from app.repositories.score_repository import ScoreRepository


def _normalized_company(ticker: str = "ABC", active: bool = True) -> NormalizedCompany:
    return NormalizedCompany(
        ticker=ticker,
        company_name="Alphabet Beta Corp",
        exchange="NYSE",
        cik="0000012345",
        sector="Technology",
        industry="Software",
        active=active,
    )


def _quarter(fiscal_year: int, fiscal_quarter: int, revenue: float = 1000.0) -> QuarterlyFinancials:
    return QuarterlyFinancials(
        fiscal_year=fiscal_year,
        fiscal_quarter=fiscal_quarter,
        period_end_date=date(fiscal_year, 3 * fiscal_quarter, 28),
        filing_date=date(fiscal_year, 3 * fiscal_quarter + 1, 15),
        revenue=revenue,
        gross_profit=revenue * 0.6,
        operating_income=revenue * 0.2,
        net_income=revenue * 0.15,
        eps_diluted=1.23,
        operating_cash_flow=revenue * 0.25,
        capital_expenditures=-revenue * 0.05,
        cash_and_equivalents=5000.0,
        total_assets=20000.0,
        total_debt=4000.0,
        shareholders_equity=10000.0,
    )


async def test_company_upsert_is_idempotent_and_creates_once(db_session):
    repo = CompanyRepository(db_session)
    company, created = await repo.upsert(_normalized_company())
    assert created is True
    assert company.ticker == "ABC"

    company_again, created_again = await repo.upsert(_normalized_company())
    assert created_again is False
    assert company_again.id == company.id
    await db_session.commit()

    assert await repo.count_companies(active_only=False) == 1


async def test_mark_inactive_except_preserves_history_soft_delete(db_session):
    repo = CompanyRepository(db_session)
    await repo.upsert(_normalized_company("AAA"))
    await repo.upsert(_normalized_company("BBB"))
    await db_session.commit()

    deactivated = await repo.mark_inactive_except({"AAA"}, exchange="NYSE")
    await db_session.commit()

    assert deactivated == 1
    bbb = await repo.get_by_ticker("BBB")
    assert bbb is not None  # row still exists -- soft delete, not removed
    assert bbb.active is False
    aaa = await repo.get_by_ticker("AAA")
    assert aaa.active is True


async def test_financial_quarter_upsert_updates_in_place_without_duplicating(db_session):
    company_repo = CompanyRepository(db_session)
    company, _ = await company_repo.upsert(_normalized_company())
    await db_session.commit()

    fin_repo = FinancialRepository(db_session)
    record, created = await fin_repo.upsert_quarter(company.id, _quarter(2023, 1, revenue=1000.0))
    assert created is True

    # Restatement: same fiscal period, revised revenue -- should update the
    # existing row, not create a duplicate.
    updated_record, created_again = await fin_repo.upsert_quarter(
        company.id, _quarter(2023, 1, revenue=1050.0)
    )
    assert created_again is False
    assert updated_record.id == record.id
    await db_session.commit()

    assert await fin_repo.count_quarters(company.id) == 1
    stored = await fin_repo.get_quarter(company.id, 2023, 1)
    assert float(stored.revenue) == 1050.0


async def test_financial_quarter_unique_constraint_enforced_at_db_level(db_session):
    company_repo = CompanyRepository(db_session)
    company, _ = await company_repo.upsert(_normalized_company())
    await db_session.flush()

    db_session.add(
        FinancialQuarter(
            company_id=company.id,
            fiscal_year=2023,
            fiscal_quarter=1,
            period_end_date=date(2023, 3, 31),
        )
    )
    await db_session.flush()

    db_session.add(
        FinancialQuarter(
            company_id=company.id,
            fiscal_year=2023,
            fiscal_quarter=1,
            period_end_date=date(2023, 3, 31),
        )
    )
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


def _score_result(score: float = 80.0) -> FundamentalScoreResult:
    inputs = FundamentalInputs(
        quarters_available=8,
        revenue_growth_yoy=0.1,
        revenue_growth_trend=TrendDirection.INCREASING,
        operating_margin=0.2,
        operating_margin_change=0.01,
        operating_margin_trend=TrendDirection.STABLE,
        fcf_latest=100.0,
        fcf_margin=0.1,
        fcf_growth_yoy=0.15,
        fcf_pattern=FCFPattern.CONSISTENTLY_INCREASING,
        eps_growth_yoy=0.12,
        eps_transition=EPSTransition.NORMAL,
        eps_growth_trend=TrendDirection.INCREASING,
        roic=0.18,
        leverage=LeverageResult(debt_to_equity=0.4, debt_to_assets=0.2, negative_equity=False),
        cash_and_equivalents=500.0,
        total_debt=400.0,
        total_assets=2000.0,
    )
    return FundamentalScoreResult(
        revenue_score=12.0,
        margin_score=13.0,
        free_cash_flow_score=17.0,
        eps_score=12.0,
        roic_score=13.0,
        debt_score=8.0,
        cash_score=score - 75.0,
        fundamental_score=score,
        inputs=inputs,
    )


async def test_score_insert_never_overwrites_history(db_session):
    company_repo = CompanyRepository(db_session)
    company, _ = await company_repo.upsert(_normalized_company())
    await db_session.commit()

    score_repo = ScoreRepository(db_session)
    await score_repo.insert_score(company.id, date(2024, 1, 1), _score_result(80.0))
    await score_repo.insert_score(company.id, date(2024, 4, 1), _score_result(85.0))
    await db_session.commit()

    latest = await score_repo.get_latest_for_company(company.id)
    assert latest.fundamental_score == 85.0
    assert latest.calculation_date == date(2024, 4, 1)

    all_scores = (await db_session.execute(select(FundamentalScore))).scalars().all()
    assert len(all_scores) == 2
