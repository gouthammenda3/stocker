"""Integration tests for the FastAPI layer: real ASGI routing + real
(SQLite-backed) persistence, no mocked business logic.
"""

from __future__ import annotations

from datetime import date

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
from app.repositories.company_repository import CompanyRepository
from app.repositories.financial_repository import FinancialRepository
from app.repositories.score_repository import ScoreRepository


async def _seed_company_with_history(db_session, ticker: str = "XYZ", score: float = 91.4):
    company, _ = await CompanyRepository(db_session).upsert(
        NormalizedCompany(
            ticker=ticker,
            company_name="Example Corporation",
            exchange="NYSE",
            cik="0000099999",
            sector="Technology",
            industry="Software",
        )
    )
    await db_session.flush()

    fin_repo = FinancialRepository(db_session)
    for i, fiscal_year in enumerate((2022, 2023)):
        for fiscal_quarter in (1, 2, 3, 4):
            revenue = 1000.0 + 50.0 * (i * 4 + fiscal_quarter)
            period_end_month = 3 * fiscal_quarter
            filing_year, filing_month = (
                (fiscal_year, period_end_month + 1)
                if period_end_month < 12
                else (fiscal_year + 1, 1)
            )
            quarter = QuarterlyFinancials(
                fiscal_year=fiscal_year,
                fiscal_quarter=fiscal_quarter,
                period_end_date=date(fiscal_year, period_end_month, 28),
                filing_date=date(filing_year, filing_month, 15),
                revenue=revenue,
                gross_profit=revenue * 0.6,
                operating_income=revenue * 0.24,
                net_income=revenue * 0.15,
                eps_diluted=1.0 + 0.1 * (i * 4 + fiscal_quarter),
                operating_cash_flow=revenue * 0.3,
                capital_expenditures=-revenue * 0.05,
                cash_and_equivalents=5000.0,
                total_assets=20000.0,
                total_debt=4000.0,
                shareholders_equity=10000.0,
            )
            await fin_repo.upsert_quarter(company.id, quarter, free_cash_flow=revenue * 0.25)

    inputs = FundamentalInputs(
        quarters_available=8,
        revenue_growth_yoy=0.14,
        revenue_growth_trend=TrendDirection.INCREASING,
        operating_margin=0.24,
        operating_margin_change=0.01,
        operating_margin_trend=TrendDirection.STABLE,
        fcf_latest=300.0,
        fcf_margin=0.25,
        fcf_growth_yoy=0.19,
        fcf_pattern=FCFPattern.CONSISTENTLY_INCREASING,
        eps_growth_yoy=0.2,
        eps_transition=EPSTransition.NORMAL,
        eps_growth_trend=TrendDirection.INCREASING,
        roic=0.21,
        leverage=LeverageResult(debt_to_equity=0.42, debt_to_assets=0.2, negative_equity=False),
        cash_and_equivalents=5000.0,
        total_debt=4000.0,
        total_assets=20000.0,
    )
    result = FundamentalScoreResult(
        revenue_score=13.0,
        margin_score=14.0,
        free_cash_flow_score=18.0,
        eps_score=12.0,
        roic_score=14.0,
        debt_score=8.0,
        cash_score=8.0,
        fundamental_score=score,
        inputs=inputs,
    )
    await ScoreRepository(db_session).insert_score(company.id, date(2024, 1, 1), result)
    await db_session.commit()
    return company


async def test_health_endpoint(api_client):
    response = await api_client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_list_and_get_company(db_session, api_client):
    await _seed_company_with_history(db_session)

    list_response = await api_client.get("/companies")
    assert list_response.status_code == 200
    body = list_response.json()
    assert body["total"] == 1
    assert body["items"][0]["ticker"] == "XYZ"

    detail_response = await api_client.get("/companies/XYZ")
    assert detail_response.status_code == 200
    assert detail_response.json()["company_name"] == "Example Corporation"


async def test_get_company_not_found(api_client):
    response = await api_client.get("/companies/NOPE")
    assert response.status_code == 404


async def test_company_financials_endpoint(db_session, api_client):
    await _seed_company_with_history(db_session)

    response = await api_client.get("/companies/XYZ/financials")
    assert response.status_code == 200
    body = response.json()
    assert body["ticker"] == "XYZ"
    assert len(body["quarters"]) == 8
    assert body["quarters"][0]["fiscal_year"] == 2022


async def test_company_fundamentals_endpoint(db_session, api_client):
    await _seed_company_with_history(db_session, score=91.4)

    response = await api_client.get("/companies/XYZ/fundamentals")
    assert response.status_code == 200
    body = response.json()
    assert body["score"]["fundamental_score"] == 91.4
    # Auditability: component scores + key metrics must be present.
    assert body["score"]["revenue_score"] == 13.0
    assert body["score"]["roic"] == 0.21


async def test_screening_endpoint_ranks_and_filters(db_session, api_client):
    await _seed_company_with_history(db_session, ticker="HIGH", score=91.4)
    await _seed_company_with_history(db_session, ticker="LOW", score=40.0)

    response = await api_client.get("/screening/fundamentals", params={"min_score": 75})
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["ticker"] == "HIGH"
    assert body["items"][0]["fundamental_score"] == 91.4
    assert "component_scores" in body["items"][0]


async def test_screening_endpoint_pagination(db_session, api_client):
    for i in range(3):
        await _seed_company_with_history(db_session, ticker=f"CO{i}", score=80.0 + i)

    response = await api_client.get(
        "/screening/fundamentals", params={"min_score": 0, "limit": 2, "offset": 0}
    )
    body = response.json()
    assert body["total"] == 3
    assert len(body["items"]) == 2
    # Ranked descending by score.
    assert body["items"][0]["fundamental_score"] >= body["items"][1]["fundamental_score"]
