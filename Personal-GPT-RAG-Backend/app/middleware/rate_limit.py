"""
Rate limiting middleware – Redis-backed sliding-window per-IP limiter.
Supports tiered limits per endpoint pattern.
Falls back to in-memory if Redis is unavailable.
"""

from __future__ import annotations

import time
from collections import defaultdict

import redis.asyncio as aioredis
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.config import get_settings

import structlog

logger = structlog.get_logger(__name__)

# Lua script for atomic sliding-window rate limiting in Redis
_SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])

redis.call('ZREMRANGEBYSCORE', key, 0, now - window)
local count = redis.call('ZCARD', key)

if count < limit then
    redis.call('ZADD', key, now, now .. '-' .. math.random(1000000))
    redis.call('EXPIRE', key, window)
    return 0
end
return 1
"""

# ── Tiered rate limits (requests per window) ──
# Format: (path_prefix, max_requests, window_seconds)
_TIERED_LIMITS: list[tuple[str, int, int]] = [
    ("/api/v1/auth/login", 5, 60),
    ("/api/v1/auth/register", 3, 60),
    ("/api/v1/auth/forgot-password", 3, 60),
    ("/api/v1/auth/resend-otp", 3, 60),
    ("/api/v1/auth/verify-otp", 10, 60),
    ("/api/v1/auth/reset-password", 5, 60),
    ("/api/v1/query", 20, 60),
    ("/api/v1/upload", 10, 60),
    ("/api/v1/gdrive/sync", 5, 60),
    ("/api/v1/ws/chat", 10, 60),
]


def _get_limit_for_path(path: str, default_max: int, default_window: int) -> tuple[int, int]:
    """Return (max_requests, window_seconds) for the given path."""
    for prefix, max_req, window in _TIERED_LIMITS:
        if path.startswith(prefix):
            return max_req, window
    return default_max, default_window


class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    Sliding-window per-IP rate limiter with tiered limits per endpoint.
    Uses Redis (shared across workers) with in-memory fallback.
    """

    EXEMPT_PATHS = frozenset(
        ("/", "/docs", "/openapi.json", "/redoc", "/metrics",
         "/api/v1/health", "/api/v1/readyz", "/api/v1/livez")
    )

    def __init__(self, app, max_requests: int | None = None, window_seconds: int = 60):
        super().__init__(app)
        settings = get_settings()
        self._default_max = max_requests or settings.rate_limit_per_minute
        self._default_window = window_seconds
        # In-memory fallback
        self._store: dict[str, list[float]] = defaultdict(list)
        # Redis (lazy init)
        self._redis: aioredis.Redis | None = None
        self._redis_url = settings.redis_url
        self._redis_failed = False
        self._lua_sha: str | None = None

    async def _get_redis(self) -> aioredis.Redis | None:
        if self._redis_failed:
            return None
        if self._redis is None:
            try:
                self._redis = aioredis.from_url(self._redis_url, decode_responses=True)
                await self._redis.ping()
                self._lua_sha = await self._redis.script_load(_SLIDING_WINDOW_LUA)
            except Exception:
                logger.warning("rate_limit_redis_unavailable, using in-memory fallback")
                self._redis_failed = True
                self._redis = None
                return None
        return self._redis

    async def _check_redis(self, client_ip: str, max_requests: int, window: int) -> bool:
        """Returns True if rate limit is exceeded (Redis path)."""
        r = await self._get_redis()
        if r is None:
            return self._check_memory(client_ip, max_requests, window)
        try:
            key = f"rl:{client_ip}:{window}:{max_requests}"
            now = time.time()
            exceeded = await r.evalsha(
                self._lua_sha, 1, key, str(now), str(window), str(max_requests)
            )
            return bool(exceeded)
        except Exception:
            return self._check_memory(client_ip, max_requests, window)

    def _check_memory(self, client_ip: str, max_requests: int, window: int) -> bool:
        """Returns True if rate limit is exceeded (in-memory fallback)."""
        now = time.time()
        cutoff = now - window
        key = f"{client_ip}:{window}:{max_requests}"
        timestamps = self._store[key]
        self._store[key] = timestamps = [t for t in timestamps if t > cutoff]
        if len(timestamps) >= max_requests:
            return True
        timestamps.append(now)
        return False

    async def dispatch(self, request: Request, call_next):
        if request.url.path in self.EXEMPT_PATHS:
            return await call_next(request)

        client_ip = request.client.host if request.client else "0.0.0.0"
        max_requests, window = _get_limit_for_path(
            request.url.path, self._default_max, self._default_window
        )

        if await self._check_redis(client_ip, max_requests, window):
            return Response(
                content='{"detail":{"code":"RATE_LIMIT_EXCEEDED","message":"Rate limit exceeded. Try again later."}}',
                status_code=429,
                media_type="application/json",
                headers={"Retry-After": str(window)},
            )

        return await call_next(request)
