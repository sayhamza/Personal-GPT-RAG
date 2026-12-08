"""
Authentication dependencies for FastAPI.

Design:
- JWT is the default and consistent auth mechanism across protected API routes.
- API key auth is an explicit, separate dependency for selected machine endpoints.
"""

from __future__ import annotations

from fastapi import Cookie, Depends, HTTPException, Request, Security, WebSocket, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.db_models import User
from app.auth.security import decode_token, hash_api_key


# Security schemes for OpenAPI/Swagger lock icon support.
# auto_error=False lets us support cookie-or-bearer JWT fallback cleanly.
jwt_bearer_scheme = HTTPBearer(auto_error=False)
api_key_header_scheme = APIKeyHeader(name="X-API-Key", auto_error=False)


def _extract_access_token(
    access_token_cookie: str | None,
    bearer_credentials: HTTPAuthorizationCredentials | None,
) -> str | None:
    """Resolve access token from cookie first, then Authorization header."""
    if access_token_cookie:
        return access_token_cookie

    if bearer_credentials and bearer_credentials.scheme.lower() == "bearer":
        return bearer_credentials.credentials

    return None


async def _load_active_user(db: AsyncSession, user_id: str) -> User:
    """Load an active user by id or raise 401."""
    result = await db.execute(select(User).where(User.id == user_id, User.is_active == True))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or deactivated")
    return user


async def _validate_access_token_to_user(token: str, db: AsyncSession) -> User:
    """Validate JWT access token and return active user."""
    payload = decode_token(token)
    if not payload or payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token payload")

    return await _load_active_user(db, user_id)


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
    access_token: str | None = Cookie(default=None),
    bearer_credentials: HTTPAuthorizationCredentials | None = Security(jwt_bearer_scheme),
) -> User:
    """
    Default user auth dependency (JWT only).

    Extract and validate access token from:
    1. HTTP-only cookie (access_token)
    2. Authorization: Bearer <token> header
    """
    token = _extract_access_token(access_token, bearer_credentials)

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return await _validate_access_token_to_user(token, db)


async def get_current_user_api_key(
    db: AsyncSession = Depends(get_db),
    api_key_header: str | None = Security(api_key_header_scheme),
) -> User:
    """Explicit API key auth dependency for machine-to-machine endpoints."""
    if not api_key_header:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="API key required")
    return await _validate_api_key(api_key_header, db)


async def get_current_user_any(
    request: Request,
    db: AsyncSession = Depends(get_db),
    access_token: str | None = Cookie(default=None),
    bearer_credentials: HTTPAuthorizationCredentials | None = Security(jwt_bearer_scheme),
    api_key_header: str | None = Security(api_key_header_scheme),
) -> User:
    """
    Hybrid dependency for selected endpoints that intentionally accept either JWT or API key.
    """
    token = _extract_access_token(access_token, bearer_credentials)
    if token:
        return await _validate_access_token_to_user(token, db)

    if api_key_header:
        return await _validate_api_key(api_key_header, db)

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )


def _require_verified(user: User) -> User:
    """Shared check: raise 403 if user email is not verified."""
    if not user.is_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email not verified. Please verify your email first.",
        )
    return user


async def get_verified_user(current_user: User = Depends(get_current_user)) -> User:
    """Dependency: require the user to have a verified email."""
    return _require_verified(current_user)


async def get_verified_user_api_key(current_user: User = Depends(get_current_user_api_key)) -> User:
    """Dependency: require verified user via API key auth path."""
    return _require_verified(current_user)


async def _validate_api_key(api_key: str, db: AsyncSession) -> User:
    """Validate API key and return the associated user."""
    from app.models.db_models import APIKey
    from datetime import datetime, timezone

    key_hashed = hash_api_key(api_key)
    result = await db.execute(
        select(APIKey).where(APIKey.key_hash == key_hashed, APIKey.is_active == True)
    )
    api_key_record = result.scalar_one_or_none()

    if not api_key_record:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")

    if api_key_record.expires_at and api_key_record.expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="API key expired")

    # Update last_used
    api_key_record.last_used = datetime.now(timezone.utc)
    await db.commit()

    # Fetch user
    result = await db.execute(select(User).where(User.id == api_key_record.user_id, User.is_active == True))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="API key owner not found")

    return user


async def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """Dependency: require admin role."""
    if current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    return current_user


async def authenticate_websocket(websocket: WebSocket) -> User | None:
    """
    Authenticate a WebSocket connection via the access_token cookie.
    Returns the verified User or None if authentication fails.
    Reuses the same token validation logic as HTTP endpoints.
    """
    from app.database import async_session_factory

    token = websocket.cookies.get("access_token")
    if not token:
        return None

    payload = decode_token(token)
    if not payload or payload.get("type") != "access":
        return None

    user_id = payload.get("sub")
    if not user_id:
        return None

    try:
        async with async_session_factory() as db:
            user = await _load_active_user(db, user_id)
            if not user.is_verified:
                return None
            return user
    except Exception:
        return None
