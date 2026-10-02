"""Sector/industry enrichment and peer-group computation.

Phase 1 stores ``Company.sector``/``industry`` columns but never actually
populates them (``SECClient.get_company_profile`` exists but was never
wired into the Phase 1 sync pipeline). Phase 2 needs these fields for peer
selection, so this module adds the missing enrichment step here rather
than retrofitting ``market_universe_service`` -- the Phase 1 universe sync
job is left untouched, per the "do not redesign Phase 1" instruction.

Peer-selection policy (spec: "Prefer industry-level peers... use sector as
fallback... do not assume every company in the same broad sector is a
meaningful peer"):

- INDUSTRY peers: every other active company sharing the exact same
  ``industry`` string (SEC SIC description, e.g. "Pharmaceutical
  Preparations").
- SECTOR peers: every other active company sharing the same ``sector``
  (SEC SIC-derived sector, e.g. "Health Care") -- a strictly broader,
  lower-quality fallback group used only when industry peers are sparse
  or a given metric needs a wider sample.

Both groups are always (re)computed and persisted side by side (a company
simultaneously has an INDUSTRY peer list and a SECTOR peer list); it is the
*valuation* layer, not this module, that decides to prefer industry over
sector when choosing a single number to score against.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from dataclasses import dataclass

from app.clients.sec_client import SECClient
from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.db.models.company import Company
from app.db.models.company_peer import PeerRelationshipType
from app.db.session import AsyncSessionLocal
from app.repositories.company_repository import CompanyRepository
from app.repositories.peer_repository import PeerRepository

logger = get_logger(__name__)


@dataclass(slots=True)
class PeerGroupSummary:
    companies_considered: int = 0
    missing_classification: int = 0
    industry_groups: int = 0
    sector_groups: int = 0
    enriched_profiles: int = 0
    enrichment_failures: int = 0


def group_companies_by_field(
    companies: list[Company], field_name: str
) -> dict[str, list[int]]:
    """Group company ids by a non-null, non-blank ``field_name`` value
    (``"industry"`` or ``"sector"``). Companies missing that
    classification are excluded entirely from the resulting groups (they
    simply have no peers of that relationship type, rather than being
    grouped into a meaningless catch-all "unknown" bucket)."""
    groups: dict[str, list[int]] = defaultdict(list)
    for company in companies:
        value = getattr(company, field_name)
        if value:
            groups[value].append(company.id)
    return dict(groups)


async def enrich_missing_sector_industry(
    sec_client: SECClient, companies: list[Company], *, settings: Settings
) -> tuple[int, int]:
    """Populate ``sector``/``industry`` (via SEC's SIC-derived profile) for
    companies missing either field. Returns ``(enriched, failed)``.

    Tolerant of individual-company failures (missing CIK, SEC request
    error): one bad profile lookup never aborts the whole run.
    """
    to_enrich = [c for c in companies if c.cik and (not c.sector or not c.industry)]
    if not to_enrich:
        return 0, 0

    enriched = 0
    failed = 0
    semaphore = asyncio.Semaphore(settings.api_request_concurrency)

    async def _enrich_one(company: Company) -> None:
        nonlocal enriched, failed
        async with semaphore:
            try:
                profile = await sec_client.get_company_profile(company.cik)
            except Exception:
                failed += 1
                logger.exception("Sector/industry profile lookup failed for %s", company.ticker)
                return
            if profile.sector is None and profile.industry is None:
                logger.info("No sector/industry classification available for %s", company.ticker)
                return
            async with AsyncSessionLocal() as session:
                repo = CompanyRepository(session)
                db_company = await repo.get_by_id(company.id)
                if db_company is not None:
                    await repo.update_profile(
                        db_company, sector=profile.sector, industry=profile.industry
                    )
                    await session.commit()
            company.sector = company.sector or profile.sector
            company.industry = company.industry or profile.industry
            enriched += 1

    await asyncio.gather(*(_enrich_one(c) for c in to_enrich))
    return enriched, failed


async def calculate_all_peer_groups(*, settings: Settings | None = None) -> PeerGroupSummary:
    """Recompute INDUSTRY and SECTOR peer groups for every active company.

    Each company's peer list is fully replaced (delete-then-reinsert) so
    stale edges never accumulate as the universe/classifications change.
    """
    settings = settings or get_settings()
    summary = PeerGroupSummary()

    async with AsyncSessionLocal() as session:
        companies = await CompanyRepository(session).list_all_active(exchange="NYSE")
    summary.companies_considered = len(companies)

    async with SECClient(settings) as sec_client:
        enriched, failed = await enrich_missing_sector_industry(
            sec_client, companies, settings=settings
        )
    summary.enriched_profiles = enriched
    summary.enrichment_failures = failed

    summary.missing_classification = sum(
        1 for c in companies if not c.sector and not c.industry
    )

    industry_groups = group_companies_by_field(companies, "industry")
    sector_groups = group_companies_by_field(companies, "sector")
    summary.industry_groups = len(industry_groups)
    summary.sector_groups = len(sector_groups)

    async with AsyncSessionLocal() as session:
        peer_repo = PeerRepository(session)
        for group in industry_groups.values():
            for company_id in group:
                peers = [cid for cid in group if cid != company_id]
                await peer_repo.replace_peers(
                    company_id, peers, relationship_type=PeerRelationshipType.INDUSTRY
                )
        for group in sector_groups.values():
            for company_id in group:
                peers = [cid for cid in group if cid != company_id]
                await peer_repo.replace_peers(
                    company_id, peers, relationship_type=PeerRelationshipType.SECTOR
                )
        await session.commit()

    logger.info(
        "Peer group calculation complete: companies=%d industry_groups=%d sector_groups=%d "
        "enriched=%d enrichment_failures=%d missing_classification=%d",
        summary.companies_considered,
        summary.industry_groups,
        summary.sector_groups,
        summary.enriched_profiles,
        summary.enrichment_failures,
        summary.missing_classification,
    )
    return summary
