"""CLI entrypoint: ``python -m app.jobs.calculate_scores``

Recalculates the fundamental score for every active NYSE company from its
persisted quarterly history. Inserts a new, dated score row per company
(never overwrites prior scores).
"""

from __future__ import annotations

import asyncio

from app.core.logging import configure_logging, get_logger
from app.services.scoring_service import calculate_all_scores

configure_logging()
logger = get_logger(__name__)


async def main() -> None:
    summary = await calculate_all_scores()
    print(summary.as_report())


if __name__ == "__main__":
    asyncio.run(main())
