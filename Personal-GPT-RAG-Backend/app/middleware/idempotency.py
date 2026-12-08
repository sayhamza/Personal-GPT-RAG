"""
Idempotency key support for mutation endpoints.
Prevents duplicate operations when clients retry requests.

Usage in endpoints:
    @router.post("/upload")
    async def upload_file(
        ...,
        idempotency: IdempotencyResult = Depends(get_idempotency),
    ):
        if idempotency.is_cached:
            return JSONResponse(content=idempotency.cached_response)
        # ... process request ...
        await idempotency.store_response(response_dict)
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

import redis.asyncio as aioredis
from fastapi import Header

from app.config import get_settings

import structlog

logger = structlog.get_logger(__name__)

_redis: aioredis.Redis | None = None
_redis_failed = False

# Idempotency key TTL: 24 hours
_IDEMPOTENCY_TTL = 86400


async def _get_redis() -> aioredis.Redis | None:
    global _redis, _redis_failed
    if _redis_failed:
        return None
    if _redis is None:
        try:
            settings = get_settings()
            _redis = aioredis.from_url(settings.redis_url, decode_responses=True)
            await _redis.ping()
        except Exception:
            _redis_failed = True
            _redis = None
            return None
    return _redis


@dataclass
class IdempotencyResult:
    """Result of idempotency check."""
    key: str | None = None
    is_cached: bool = False
    cached_response: dict | None = None
    _redis_conn: aioredis.Redis | None = field(default=None, repr=False)

    async def store_response(self, response: dict, ttl: int = _IDEMPOTENCY_TTL) -> None:
        """Store the response for this idempotency key."""
        if not self.key or not self._redis_conn:
            return
        try:
            await self._redis_conn.setex(
                f"idempotency:{self.key}",
                ttl,
                json.dumps(response),
            )
        except Exception as e:
            logger.warning("idempotency_store_failed", error=str(e))


async def get_idempotency(
    x_idempotency_key: str | None = Header(default=None, alias="X-Idempotency-Key"),
) -> IdempotencyResult:
    """
    FastAPI dependency: checks for a cached response under the idempotency key.
    If no key is provided, idempotency is skipped (no-op).
    """
    if not x_idempotency_key:
        return IdempotencyResult()

    r = await _get_redis()
    if not r:
        return IdempotencyResult(key=x_idempotency_key)

    try:
        cached = await r.get(f"idempotency:{x_idempotency_key}")
        if cached:
            return IdempotencyResult(
                key=x_idempotency_key,
                is_cached=True,
                cached_response=json.loads(cached),
                _redis_conn=r,
            )
        return IdempotencyResult(key=x_idempotency_key, _redis_conn=r)
    except Exception:
        return IdempotencyResult(key=x_idempotency_key)
