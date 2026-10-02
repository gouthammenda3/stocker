"""Data-access layer for ``CompanyPeer`` records.

Unlike valuation snapshots, peer relationships are not an append-only
history: a company's peer group is recomputed periodically as the
universe/sector-industry classifications change, so each recomputation
replaces (delete-then-reinsert) the rows for a given
``(company_id, relationship_type)`` rather than accumulating stale edges.
"""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.company_peer import CompanyPeer, PeerRelationshipType


class PeerRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_peers(
        self, company_id: int, *, relationship_type: PeerRelationshipType | None = None
    ) -> list[CompanyPeer]:
        stmt = select(CompanyPeer).where(CompanyPeer.company_id == company_id)
        if relationship_type is not None:
            stmt = stmt.where(CompanyPeer.relationship_type == relationship_type)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def list_peer_company_ids(
        self, company_id: int, *, relationship_type: PeerRelationshipType
    ) -> list[int]:
        stmt = select(CompanyPeer.peer_company_id).where(
            CompanyPeer.company_id == company_id,
            CompanyPeer.relationship_type == relationship_type,
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def replace_peers(
        self,
        company_id: int,
        peer_company_ids: list[int],
        *,
        relationship_type: PeerRelationshipType,
        similarity_score: float | None = None,
    ) -> list[CompanyPeer]:
        """Replace all peers of ``relationship_type`` for ``company_id``
        with the supplied list (delete-then-reinsert). A company is never
        recorded as its own peer."""
        await self._session.execute(
            delete(CompanyPeer).where(
                CompanyPeer.company_id == company_id,
                CompanyPeer.relationship_type == relationship_type,
            )
        )
        records = [
            CompanyPeer(
                company_id=company_id,
                peer_company_id=peer_id,
                relationship_type=relationship_type,
                similarity_score=similarity_score,
            )
            for peer_id in peer_company_ids
            if peer_id != company_id
        ]
        self._session.add_all(records)
        await self._session.flush()
        return records
