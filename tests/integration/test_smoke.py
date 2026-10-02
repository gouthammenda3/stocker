"""Sanity check for the integration-test fixtures (DB engine wiring)."""

from __future__ import annotations

from sqlalchemy import select

from app.db.models.company import Company


async def test_tables_created(db_session):
    result = await db_session.execute(select(Company))
    assert result.scalars().all() == []


async def test_api_health(api_client):
    response = await api_client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
