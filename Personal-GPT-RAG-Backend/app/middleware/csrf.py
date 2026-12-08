"""
CSRF protection middleware.
Validates X-CSRF-Token header matches the csrf_token cookie for cookie-based auth.
Stateless auth (Bearer token, API key) is exempt.
Cross-origin requests with a recognized CORS origin are exempt — CORS itself
provides equivalent protection for those requests.
"""

from __future__ import annotations

import secrets

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response


class CSRFMiddleware(BaseHTTPMiddleware):
    """CSRF validation for state-changing requests using cookie auth."""

    SAFE_METHODS = frozenset(("GET", "HEAD", "OPTIONS"))
    EXEMPT_PATHS = frozenset((
        "/api/v1/auth/login",
        "/api/v1/auth/register",
        "/api/v1/auth/refresh",
        "/api/v1/auth/verify-otp",
        "/api/v1/auth/resend-otp",
        "/api/v1/auth/forgot-password",
        "/api/v1/auth/reset-password",
        "/api/v1/auth/google",
        "/",
        "/docs",
        "/openapi.json",
    ))

    async def dispatch(self, request: Request, call_next):
        # Safe methods don't need CSRF
        if request.method in self.SAFE_METHODS:
            return await call_next(request)

        # Exempt paths
        if request.url.path in self.EXEMPT_PATHS:
            return await call_next(request)

        # WebSocket connections
        if request.url.path.startswith("/api/v1/ws/"):
            return await call_next(request)

        # Stateless auth methods skip CSRF (they're not vulnerable to CSRF)
        if request.headers.get("X-API-Key"):
            return await call_next(request)
        if request.headers.get("Authorization", "").startswith("Bearer "):
            return await call_next(request)

        # Cross-origin requests from a recognized CORS origin are exempt.
        # CORS preflight already enforces that only allowed origins can read
        # responses, which provides equivalent CSRF protection.
        origin = request.headers.get("Origin", "")
        if origin:
            try:
                from app.config import get_settings
                allowed = {o.strip() for o in get_settings().cors_origins.split(",")}
                if origin in allowed:
                    return await call_next(request)
            except Exception:
                pass

        # Cookie-based auth requires CSRF validation
        csrf_cookie = request.cookies.get("csrf_token")
        csrf_header = request.headers.get("X-CSRF-Token")

        if csrf_cookie and csrf_header:
            if not secrets.compare_digest(csrf_cookie, csrf_header):
                return Response(
                    content='{"detail":"CSRF token mismatch"}',
                    status_code=403,
                    media_type="application/json",
                )
        elif request.cookies.get("access_token"):
            # Cookie auth present but no CSRF – reject
            return Response(
                content='{"detail":"CSRF token required"}',
                status_code=403,
                media_type="application/json",
            )

        return await call_next(request)
