"""CompanyPeer model: peer-group relationships used for peer-relative
valuation comparisons.

Peer selection deliberately prefers industry-level grouping over broad
sector grouping (spec: "Do not assume every company in the same broad
sector is a meaningful peer... Prefer industry-level peers where
possible"). ``relationship_type`` records which rule produced the edge so
peer comparisons remain auditable.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Enum as SAEnum
from sqlalchemy import Float, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.company import Company

import enum


class PeerRelationshipType(str, enum.Enum):
    INDUSTRY = "INDUSTRY"
    SECTOR = "SECTOR"
    MANUAL = "MANUAL"
    AUTO_SELECTED = "AUTO_SELECTED"


class CompanyPeer(TimestampMixin, Base):
    __tablename__ = "company_peers"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    company_id: Mapped[int] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    peer_company_id: Mapped[int] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    relationship_type: Mapped[PeerRelationshipType] = mapped_column(
        SAEnum(PeerRelationshipType, name="peer_relationship_type"), nullable=False
    )
    similarity_score: Mapped[float | None] = mapped_column(Float, nullable=True)

    company: Mapped["Company"] = relationship(
        back_populates="peers", foreign_keys=[company_id]
    )
    peer_company: Mapped["Company"] = relationship(foreign_keys=[peer_company_id])

    __table_args__ = (
        UniqueConstraint(
            "company_id", "peer_company_id", "relationship_type", name="uq_company_peer_relationship"
        ),
    )

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<CompanyPeer company_id={self.company_id} "
            f"peer_company_id={self.peer_company_id} type={self.relationship_type}>"
        )
