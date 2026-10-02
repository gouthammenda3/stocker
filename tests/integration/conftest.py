"""Shared fixtures for integration tests.

Integration tests exercise real SQLAlchemy persistence and the FastAPI
app end-to-end, but never touch a live external API or a live Postgres
instance: a file-backed SQLite database (via ``aiosqlite``) stands in for
PostgreSQL, and SEC/market-data clients are mocked.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.models import Company, FinancialQuarter, FundamentalScore  # noqa: F401


@pytest_asyncio.fixture
async def async_engine():
    """A fresh in-memory SQLite database (shared across connections via
    StaticPool) with the full schema created for each test."""
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def session_factory(async_engine):
    return async_sessionmaker(bind=async_engine, expire_on_commit=False, class_=AsyncSession)


@pytest_asyncio.fixture
async def db_session(session_factory) -> AsyncIterator[AsyncSession]:
    async with session_factory() as session:
        yield session


@pytest_asyncio.fixture
async def patched_session_local(monkeypatch, session_factory):
    """Redirect every module-level ``AsyncSessionLocal`` reference used by
    the service layer (and the FastAPI ``get_session`` dependency) to the
    in-memory test database for the duration of a test.
    """
    targets = [
        "app.db.session.AsyncSessionLocal",
        "app.services.market_universe_service.AsyncSessionLocal",
        "app.services.financial_data_service.AsyncSessionLocal",
        "app.services.scoring_service.AsyncSessionLocal",
        "app.services.peer_service.AsyncSessionLocal",
        "app.services.valuation_scoring_service.AsyncSessionLocal",
    ]
    for target in targets:
        monkeypatch.setattr(target, session_factory)
    return session_factory


@pytest_asyncio.fixture
async def api_client(session_factory) -> AsyncIterator[AsyncClient]:
    """An httpx AsyncClient wired to the FastAPI app with the DB dependency
    overridden to use the in-memory test database."""
    from app.db.session import get_session
    from app.main import app

    async def _override_get_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = _override_get_session
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()


@pytest.fixture
def anyio_backend():
    return "asyncio"
