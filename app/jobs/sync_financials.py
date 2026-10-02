"""CLI entrypoint: ``python -m app.jobs.sync_financials``

Syncs quarterly fundamentals for every active NYSE company from SEC EDGAR.
Prints the standard ingestion summary (attempted/succeeded/partial/failed).
"""

from __future__ import annotations

import asyncio

from app.core.logging import configure_logging, get_logger
from app.services.financial_data_service import sync_all_financials

configure_logging()
logger = get_logger(__name__)


async def main() -> None:
    summary = await sync_all_financials()
    print(summary.as_report())


if __name__ == "__main__":
    asyncio.run(main())
