"""Integration tests for quarterly-financials ingestion using a mocked SEC
client (no live network calls) against the real persistence layer.
"""

from __future__ import annotations

from datetime import date

import pytest

from app.calculations.models import QuarterlyFinancials
from app.clients.base import NormalizedCompany
from app.repositories.company_repository import CompanyRepository
from app.repositories.financial_repository import FinancialRepository
from app.services.common import CompanyProcessingStatus
from app.services.financial_data_service import sync_all_financials, sync_company_financials


def _quarter(fiscal_year: int, fiscal_quarter: int, **overrides) -> QuarterlyFinancials:
    period_end_month = 3 * fiscal_quarter
    defaults = dict(
        fiscal_year=fiscal_year,
        fiscal_quarter=fiscal_quarter,
        period_end_date=date(fiscal_year, period_end_month, 28),
        filing_date=date(fiscal_year, period_end_month, 28),
        revenue=1000.0,
        gross_profit=600.0,
        operating_income=200.0,
        net_income=150.0,
        eps_diluted=1.0,
        operating_cash_flow=250.0,
        capital_expenditures=-50.0,
        cash_and_equivalents=5000.0,
        total_assets=20000.0,
        total_debt=4000.0,
        shareholders_equity=10000.0,
    )
    defaults.update(overrides)
    return QuarterlyFinancials(**defaults)


class FakeSECClient:
    """Stand-in for ``app.clients.sec_client.SECClient`` returning canned,
    per-CIK quarterly financials instead of making live HTTP calls."""

    def __init__(self, by_cik: dict[str, list[QuarterlyFinancials] | Exception]):
        self._by_cik = by_cik

    async def __aenter__(self) -> "FakeSECClient":
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        return None

    async def get_normalized_quarterly_financials(
        self, cik: str, max_quarters: int = 12
    ) -> list[QuarterlyFinancials]:
        result = self._by_cik.get(cik, [])
        if isinstance(result, Exception):
            raise result
        return result[-max_quarters:]


async def _seed_company(session_factory, ticker: str, cik: str) -> int:
    async with session_factory() as session:
        company, _ = await CompanyRepository(session).upsert(
            NormalizedCompany(
                ticker=ticker, company_name=f"{ticker} Inc", exchange="NYSE", cik=cik
            )
        )
        await session.commit()
        return company.id


async def test_sync_company_financials_persists_quarters_and_computes_fcf(
    patched_session_local, session_factory
):
    company_id = await _seed_company(session_factory, "ABC", "0000000001")
    fake_client = FakeSECClient(
        {"0000000001": [_quarter(2023, 1), _quarter(2023, 2)]}
    )

    status = await sync_company_financials(
        fake_client, company_id=company_id, ticker="ABC", cik="0000000001", max_quarters=8
    )

    assert status == CompanyProcessingStatus.SUCCESS
    async with session_factory() as session:
        quarters = await FinancialRepository(session).list_quarters(company_id)
    assert len(quarters) == 2
    # FCF = operating cash flow - capex (capex already negative in input,
    # so FCF should be OCF + capex per the documented sign convention).
    assert float(quarters[0].free_cash_flow) == pytest.approx(250.0 - 50.0)


async def test_sync_company_financials_missing_essential_fields_is_partial(
    patched_session_local, session_factory
):
    company_id = await _seed_company(session_factory, "DEF", "0000000002")
    fake_client = FakeSECClient(
        {"0000000002": [_quarter(2023, 1, revenue=None)]}
    )

    status = await sync_company_financials(
        fake_client, company_id=company_id, ticker="DEF", cik="0000000002", max_quarters=8
    )

    assert status == CompanyProcessingStatus.PARTIAL
    async with session_factory() as session:
        quarters = await FinancialRepository(session).list_quarters(company_id)
    assert len(quarters) == 1
    assert quarters[0].revenue is None  # persisted despite the gap


async def test_sync_company_financials_missing_cik_fails_without_crashing(
    patched_session_local, session_factory
):
    status = await sync_company_financials(
        FakeSECClient({}), company_id=1, ticker="NOCIK", cik=None, max_quarters=8
    )
    assert status == CompanyProcessingStatus.FAILED


async def test_sync_company_financials_provider_error_fails_without_crashing(
    patched_session_local, session_factory
):
    company_id = await _seed_company(session_factory, "ERR", "0000000003")
    fake_client = FakeSECClient({"0000000003": RuntimeError("SEC is down")})

    status = await sync_company_financials(
        fake_client, company_id=company_id, ticker="ERR", cik="0000000003", max_quarters=8
    )
    assert status == CompanyProcessingStatus.FAILED


async def test_sync_all_financials_continues_past_single_company_failure(
    monkeypatch, patched_session_local, session_factory
):
    good_id = await _seed_company(session_factory, "GOOD", "0000000010")
    bad_id = await _seed_company(session_factory, "BAD", "0000000011")

    fake_client = FakeSECClient(
        {
            "0000000010": [_quarter(2023, 1), _quarter(2023, 2)],
            "0000000011": RuntimeError("boom"),
        }
    )
    monkeypatch.setattr(
        "app.services.financial_data_service.SECClient", lambda settings=None: fake_client
    )

    summary = await sync_all_financials(max_quarters=8)

    assert summary.attempted == 2
    assert summary.succeeded == 1
    assert summary.failed == 1

    async with session_factory() as session:
        good_quarters = await FinancialRepository(session).list_quarters(good_id)
        bad_quarters = await FinancialRepository(session).list_quarters(bad_id)
    assert len(good_quarters) == 2
    assert len(bad_quarters) == 0
