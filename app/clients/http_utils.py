"""Shared HTTP concerns for outbound calls to external data providers:
bounded concurrency, request-rate limiting, and retry with exponential
backoff for transient failures (timeouts, 429, 5xx).

Centralizing this here means individual clients (SEC, market data) stay
focused on endpoint shapes and response normalization.
"""

from __future__ import annotations

import asyncio
import time

import httpx
from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from app.core.logging import get_logger

logger = get_logger(__name__)


class RateLimiter:
    """Token-bucket-style limiter bounding the overall request rate across
    all callers sharing this instance (e.g. one per client)."""

    def __init__(self, rate_per_second: float) -> None:
        self._interval = 1.0 / rate_per_second if rate_per_second > 0 else 0.0
        self._lock = asyncio.Lock()
        self._next_allowed_at = 0.0

    async def acquire(self) -> None:
        if self._interval <= 0:
            return
        async with self._lock:
            now = time.monotonic()
            wait = self._next_allowed_at - now
            if wait > 0:
                logger.debug("Rate limiter sleeping %.3fs", wait)
                await asyncio.sleep(wait)
                now = time.monotonic()
            self._next_allowed_at = now + self._interval


def _is_retryable_error(exc: BaseException) -> bool:
    if isinstance(exc, httpx.TransportError):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        is_retryable = status == 429 or status >= 500
        if is_retryable:
            logger.warning(
                "Retryable HTTP status %s from %s", status, exc.request.url
            )
        return is_retryable
    return False


def retryable_request(max_attempts: int):
    """Decorator factory applying exponential-backoff retry to a coroutine
    function performing a single outbound HTTP call."""
    return retry(
        reraise=True,
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential(multiplier=0.5, min=0.5, max=20),
        retry=retry_if_exception(_is_retryable_error),
    )
