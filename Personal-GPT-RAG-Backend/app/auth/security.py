"""
Security utilities – password hashing, JWT tokens, CSRF tokens.
Uses bcrypt for passwords, HS256 JWT for access/refresh tokens.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.config import get_settings


def _get_settings():
    return get_settings()

# ━━━ Password Hashing (bcrypt) ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


def hash_password(password: str) -> str:
    """Hash a password with bcrypt (auto-salt, cost factor 12)."""
    return bcrypt.hashpw(
        password.encode("utf-8"),
        bcrypt.gensalt(rounds=12),
    ).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain password against a bcrypt hash."""
    return bcrypt.checkpw(
        plain_password.encode("utf-8"),
        hashed_password.encode("utf-8"),
    )


# ━━━ JWT Tokens ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


# JWT issuer/audience constants (prevents cross-service token reuse)
_JWT_ISSUER = "personal-gpt"
_JWT_AUDIENCE = "personal-gpt-api"


def create_access_token(user_id: str, role: str = "user") -> str:
    """Create a short-lived access token (15 min)."""
    s = _get_settings()
    payload = {
        "sub": user_id,
        "role": role,
        "type": "access",
        "iss": _JWT_ISSUER,
        "aud": _JWT_AUDIENCE,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=s.jwt_access_expire_minutes),
        "iat": datetime.now(timezone.utc),
    }
    return jwt.encode(payload, s.jwt_secret_key, algorithm="HS256")


def create_refresh_token(user_id: str) -> str:
    """Create a long-lived refresh token (7 days)."""
    s = _get_settings()
    payload = {
        "sub": user_id,
        "type": "refresh",
        "iss": _JWT_ISSUER,
        "aud": _JWT_AUDIENCE,
        "jti": secrets.token_urlsafe(16),  # unique token ID
        "exp": datetime.now(timezone.utc) + timedelta(days=s.jwt_refresh_expire_days),
        "iat": datetime.now(timezone.utc),
    }
    return jwt.encode(payload, s.jwt_secret_key, algorithm="HS256")


def decode_token(token: str) -> dict | None:
    """Decode and validate a JWT token. Returns payload or None if invalid."""
    try:
        payload = jwt.decode(
            token,
            _get_settings().jwt_secret_key,
            algorithms=["HS256"],
            issuer=_JWT_ISSUER,
            audience=_JWT_AUDIENCE,
        )
        return payload
    except jwt.ExpiredSignatureError:
        return None
    except jwt.InvalidTokenError:
        return None


def hash_token(token: str) -> str:
    """SHA-256 hash of a token for DB storage (never store raw tokens)."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# ━━━ CSRF Tokens ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


def generate_csrf_token() -> str:
    """Generate a cryptographically secure CSRF token."""
    return secrets.token_urlsafe(32)


# ━━━ API Key Generation ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


def generate_api_key() -> str:
    """Generate a random API key (pgpt_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx)."""
    return f"pgpt_{secrets.token_urlsafe(32)}"


def hash_api_key(key: str) -> str:
    """Hash an API key for storage."""
    return hashlib.sha256(key.encode("utf-8")).hexdigest()
