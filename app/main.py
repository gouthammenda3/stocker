"""FastAPI application entrypoint.

Only wires together routing/startup; all business logic lives in
``app.services`` and all data access in ``app.repositories``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes import companies, fundamentals, screening
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger

configure_logging()
logger = get_logger(__name__)

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    logger.info("Stocker API starting up (log_level=%s)", settings.log_level)
    yield


app = FastAPI(
    title="Stocker - Phase 1",
    description=(
        "Foundational NYSE fundamental data and screening platform. "
        "Phase 1 only: deterministic fundamentals, no LLM, no price "
        "prediction, no buy/sell recommendations."
    ),
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/health", tags=["health"])
async def health() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(companies.router)
app.include_router(fundamentals.router)
app.include_router(screening.router)
