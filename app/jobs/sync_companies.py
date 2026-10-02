"""CLI entrypoint: ``python -m app.jobs.sync_companies``

Fetches and persists the NYSE common-stock universe from SEC EDGAR.
"""

from __future__ import annotations

import asyncio

from app.clients.sec_client import SECClient
from app.core.logging import configure_logging, get_logger
from app.services.market_universe_service import sync_nyse_universe

configure_logging()
logger = get_logger(__name__)


async def main() -> None:
    async with SECClient() as sec_client:
        summary = await sync_nyse_universe(sec_client)

    print(
        "NYSE universe sync complete\n"
        f"Fetched: {summary.fetched}\n"
        f"Included (common stock): {summary.included}\n"
        f"Excluded: {summary.excluded} {summary.exclusion_breakdown}\n"
        f"Created: {summary.created}\n"
        f"Updated: {summary.updated}\n"
        f"Deactivated: {summary.deactivated}"
    )


if __name__ == "__main__":
    asyncio.run(main())
