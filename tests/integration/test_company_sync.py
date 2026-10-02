"""Integration tests for NYSE universe synchronization using a mocked SEC
ticker/exchange response (no live network calls).
"""

from __future__ import annotations

from app.clients.base import NormalizedCompany
from app.repositories.company_repository import CompanyRepository
from app.services.market_universe_service import sync_nyse_universe


class FakeSECClient:
    def __init__(self, companies: list[NormalizedCompany]) -> None:
        self._companies = companies

    async def get_company_tickers_exchange(self) -> list[NormalizedCompany]:
        return self._companies


def _raw_universe() -> list[NormalizedCompany]:
    return [
        NormalizedCompany(ticker="GOOD", company_name="Good Operating Co", exchange="NYSE", cik="1"),
        NormalizedCompany(ticker="ANOTHER", company_name="Another Operating Co", exchange="NYSE", cik="2"),
        NormalizedCompany(ticker="WARR.WS", company_name="Warrant Co Warrants", exchange="NYSE", cik="3"),
        NormalizedCompany(ticker="PFD.PRA", company_name="Preferred Co", exchange="NYSE", cik="4"),
        NormalizedCompany(ticker="ETF1", company_name="SPDR S&P 500 ETF Trust", exchange="NYSE", cik="5"),
        NormalizedCompany(ticker="NASDQ", company_name="Wrong Exchange Co", exchange="NASDAQ", cik="6"),
        NormalizedCompany(ticker="ZVZZT", company_name="Test Symbol Co", exchange="NYSE", cik="7"),
        NormalizedCompany(ticker="REIT1", company_name="Example Realty Trust", exchange="NYSE", cik="8"),
    ]


async def test_sync_nyse_universe_filters_and_persists_only_common_stock(
    patched_session_local, session_factory
):
    summary = await sync_nyse_universe(FakeSECClient(_raw_universe()))

    assert summary.fetched == 8
    assert summary.included == 3  # GOOD, ANOTHER, REIT1
    assert summary.excluded == 5
    assert summary.created == 3

    async with session_factory() as session:
        repo = CompanyRepository(session)
        tickers = set(await repo.list_all_active_tickers(exchange="NYSE"))

    assert tickers == {"GOOD", "ANOTHER", "REIT1"}


async def test_sync_nyse_universe_deactivates_delisted_companies_without_deleting(
    patched_session_local, session_factory
):
    # First sync includes GOOD + ANOTHER.
    await sync_nyse_universe(FakeSECClient(_raw_universe()[:2]))

    # Second sync: ANOTHER has disappeared from the universe (e.g. delisted).
    await sync_nyse_universe(
        FakeSECClient(
            [NormalizedCompany(ticker="GOOD", company_name="Good Operating Co", exchange="NYSE", cik="1")]
        )
    )

    async with session_factory() as session:
        repo = CompanyRepository(session)
        another = await repo.get_by_ticker("ANOTHER")
        good = await repo.get_by_ticker("GOOD")

    assert another is not None  # preserved, not deleted
    assert another.active is False
    assert good.active is True


async def test_sync_nyse_universe_is_idempotent_on_rerun(patched_session_local, session_factory):
    first = await sync_nyse_universe(FakeSECClient(_raw_universe()))
    second = await sync_nyse_universe(FakeSECClient(_raw_universe()))

    assert first.created == 3
    assert second.created == 0
    assert second.updated == 3
