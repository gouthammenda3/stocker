"""End-to-end integration test chaining the three pipeline stages exactly
as the Phase 1 CLI jobs run them: sync financials (mocked SEC response) ->
calculate fundamental scores -> screen for top companies via the API.
"""

from __future__ import annotations

from datetime import date

from app.calculations.models import QuarterlyFinancials
from app.clients.base import NormalizedCompany
from app.repositories.company_repository import CompanyRepository
from app.services.financial_data_service import sync_company_financials
from app.services.scoring_service import calculate_all_scores


def _growing_quarter(fiscal_year: int, fiscal_quarter: int, base: float) -> QuarterlyFinancials:
    period_end_month = 3 * fiscal_quarter
    revenue = base
    return QuarterlyFinancials(
        fiscal_year=fiscal_year,
        fiscal_quarter=fiscal_quarter,
        period_end_date=date(fiscal_year, period_end_month, 28),
        filing_date=date(fiscal_year, period_end_month, 28),
        revenue=revenue,
        gross_profit=revenue * 0.6,
        operating_income=revenue * 0.25,
        net_income=revenue * 0.18,
        eps_diluted=revenue / 500.0,
        operating_cash_flow=revenue * 0.3,
        capital_expenditures=-revenue * 0.05,
        cash_and_equivalents=revenue * 2,
        total_assets=revenue * 8,
        total_debt=revenue * 1.5,
        shareholders_equity=revenue * 4,
    )


def _strong_grower_history() -> list[QuarterlyFinancials]:
    # 3 years of steadily increasing revenue -> should score well above a
    # flat/declining peer on revenue, margin, FCF, and EPS components.
    quarters = []
    base = 1000.0
    for year_offset in range(3):
        for q in (1, 2, 3, 4):
            base *= 1.04
            quarters.append(_growing_quarter(2021 + year_offset, q, base))
    return quarters


def _flat_decliner_history() -> list[QuarterlyFinancials]:
    quarters = []
    base = 1000.0
    for year_offset in range(3):
        for q in (1, 2, 3, 4):
            base *= 0.98
            quarters.append(_growing_quarter(2021 + year_offset, q, base))
    return quarters


class FakeSECClient:
    def __init__(self, by_cik: dict[str, list[QuarterlyFinancials]]):
        self._by_cik = by_cik

    async def __aenter__(self) -> "FakeSECClient":
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        return None

    async def get_normalized_quarterly_financials(
        self, cik: str, max_quarters: int = 12
    ) -> list[QuarterlyFinancials]:
        return self._by_cik.get(cik, [])[-max_quarters:]


async def test_full_pipeline_sync_score_and_screen(
    monkeypatch, patched_session_local, session_factory, api_client
):
    async with session_factory() as session:
        repo = CompanyRepository(session)
        strong, _ = await repo.upsert(
            NormalizedCompany(ticker="STRONG", company_name="Strong Grower Inc", exchange="NYSE", cik="0000000100")
        )
        weak, _ = await repo.upsert(
            NormalizedCompany(ticker="WEAK", company_name="Weak Decliner Inc", exchange="NYSE", cik="0000000200")
        )
        await session.commit()
        strong_id, weak_id = strong.id, weak.id

    fake_client = FakeSECClient(
        {
            "0000000100": _strong_grower_history(),
            "0000000200": _flat_decliner_history(),
        }
    )

    # Stage 1: sync financials (per company, mirrors sync_all_financials).
    status_strong = await sync_company_financials(
        fake_client, company_id=strong_id, ticker="STRONG", cik="0000000100", max_quarters=12
    )
    status_weak = await sync_company_financials(
        fake_client, company_id=weak_id, ticker="WEAK", cik="0000000200", max_quarters=12
    )
    assert status_strong.value == "SUCCESS"
    assert status_weak.value == "SUCCESS"

    # Stage 2: calculate fundamental scores for every active company.
    summary = await calculate_all_scores()
    assert summary.attempted == 2
    assert summary.failed == 0

    # Stage 3: screen via the real API -- the grower should rank above the
    # decliner, and the response must be fully auditable per spec.
    response = await api_client.get("/screening/fundamentals", params={"min_score": 0})
    assert response.status_code == 200
    body = response.json()
    tickers_in_order = [item["ticker"] for item in body["items"]]
    assert tickers_in_order.index("STRONG") < tickers_in_order.index("WEAK")

    strong_item = next(item for item in body["items"] if item["ticker"] == "STRONG")
    assert strong_item["revenue_growth_yoy"] is not None and strong_item["revenue_growth_yoy"] > 0
    assert set(strong_item["component_scores"].keys()) >= {
        "revenue",
        "margin",
        "free_cash_flow",
        "eps",
        "roic",
        "debt",
        "cash",
    }
