"""
Request correlation middleware – injects a unique request_id into structlog context.
Enables tracing requests across log entries and logs request duration.
"""

from __future__ import annotations

import time
import uuid

import structlog
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

logger = structlog.get_logger("request")


class CorrelationMiddleware(BaseHTTPMiddleware):
    """
    Adds a unique X-Request-ID to each request/response.
    Binds it into structlog for correlated logging.
    Logs request method, path, status, and duration.
    """

    _SKIP_LOG = frozenset(("/metrics", "/docs", "/openapi.json", "/redoc"))

    async def dispatch(self, request: Request, call_next):
        # Use caller-provided ID if present (for distributed tracing), else generate
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())

        # Bind to structlog context for this request
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)

        start = time.perf_counter()
        response: Response = await call_next(request)
        duration_ms = (time.perf_counter() - start) * 1000

        response.headers["X-Request-ID"] = request_id

        # Log request duration (skip noisy paths)
        if request.url.path not in self._SKIP_LOG:
            logger.info(
                "request_completed",
                method=request.method,
                path=request.url.path,
                status=response.status_code,
                duration_ms=round(duration_ms, 1),
            )

        return response
