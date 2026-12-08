"""
Structured API error codes and exception classes.
Provides machine-parseable error codes for frontend i18n and better error handling.
"""

from __future__ import annotations

from enum import Enum

from fastapi import HTTPException, status


class ErrorCode(str, Enum):
    """Machine-parseable error codes returned in API error responses."""

    # ── Auth ──
    AUTH_INVALID_CREDENTIALS = "AUTH_INVALID_CREDENTIALS"
    AUTH_NOT_AUTHENTICATED = "AUTH_NOT_AUTHENTICATED"
    AUTH_TOKEN_EXPIRED = "AUTH_TOKEN_EXPIRED"
    AUTH_TOKEN_INVALID = "AUTH_TOKEN_INVALID"
    AUTH_EMAIL_NOT_VERIFIED = "AUTH_EMAIL_NOT_VERIFIED"
    AUTH_ACCOUNT_DEACTIVATED = "AUTH_ACCOUNT_DEACTIVATED"
    AUTH_ACCOUNT_LOCKED = "AUTH_ACCOUNT_LOCKED"
    AUTH_REGISTRATION_DISABLED = "AUTH_REGISTRATION_DISABLED"
    AUTH_REFRESH_TOKEN_REUSED = "AUTH_REFRESH_TOKEN_REUSED"

    # ── Validation ──
    VALIDATION_FAILED = "VALIDATION_FAILED"
    VALIDATION_PASSWORD_WEAK = "VALIDATION_PASSWORD_WEAK"
    VALIDATION_DUPLICATE = "VALIDATION_DUPLICATE"
    VALIDATION_FILE_TYPE = "VALIDATION_FILE_TYPE"
    VALIDATION_FILE_SIZE = "VALIDATION_FILE_SIZE"
    VALIDATION_PATH_TRAVERSAL = "VALIDATION_PATH_TRAVERSAL"

    # ── Rate Limiting ──
    RATE_LIMIT_EXCEEDED = "RATE_LIMIT_EXCEEDED"
    TOO_MANY_ATTEMPTS = "TOO_MANY_ATTEMPTS"

    # ── Resources ──
    RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"
    RESOURCE_CONFLICT = "RESOURCE_CONFLICT"

    # ── Service ──
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    LLM_UNAVAILABLE = "LLM_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"

    # ── Idempotency ──
    IDEMPOTENCY_CONFLICT = "IDEMPOTENCY_CONFLICT"


class APIError(HTTPException):
    """Structured API exception with machine-parseable error code."""

    def __init__(
        self,
        status_code: int,
        code: ErrorCode,
        message: str,
        field: str | None = None,
        headers: dict[str, str] | None = None,
    ):
        detail = {"code": code.value, "message": message}
        if field:
            detail["field"] = field
        super().__init__(status_code=status_code, detail=detail, headers=headers)


# ── Convenience factories ──


def not_authenticated(message: str = "Not authenticated") -> APIError:
    return APIError(
        status_code=status.HTTP_401_UNAUTHORIZED,
        code=ErrorCode.AUTH_NOT_AUTHENTICATED,
        message=message,
        headers={"WWW-Authenticate": "Bearer"},
    )


def invalid_credentials() -> APIError:
    return APIError(
        status_code=status.HTTP_401_UNAUTHORIZED,
        code=ErrorCode.AUTH_INVALID_CREDENTIALS,
        message="Invalid email/username or password",
    )


def token_expired() -> APIError:
    return APIError(
        status_code=status.HTTP_401_UNAUTHORIZED,
        code=ErrorCode.AUTH_TOKEN_EXPIRED,
        message="Token has expired",
        headers={"WWW-Authenticate": "Bearer"},
    )


def token_invalid() -> APIError:
    return APIError(
        status_code=status.HTTP_401_UNAUTHORIZED,
        code=ErrorCode.AUTH_TOKEN_INVALID,
        message="Invalid or malformed token",
        headers={"WWW-Authenticate": "Bearer"},
    )


def email_not_verified() -> APIError:
    return APIError(
        status_code=status.HTTP_403_FORBIDDEN,
        code=ErrorCode.AUTH_EMAIL_NOT_VERIFIED,
        message="Email not verified. Please verify your email first.",
    )


def account_locked(retry_after_minutes: int = 15) -> APIError:
    return APIError(
        status_code=status.HTTP_423_LOCKED,
        code=ErrorCode.AUTH_ACCOUNT_LOCKED,
        message=f"Account temporarily locked due to too many failed attempts. Try again in {retry_after_minutes} minutes.",
    )


def rate_limit_exceeded(retry_after: int = 60) -> APIError:
    return APIError(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        code=ErrorCode.RATE_LIMIT_EXCEEDED,
        message="Rate limit exceeded. Try again later.",
        headers={"Retry-After": str(retry_after)},
    )


def resource_not_found(resource: str = "Resource") -> APIError:
    return APIError(
        status_code=status.HTTP_404_NOT_FOUND,
        code=ErrorCode.RESOURCE_NOT_FOUND,
        message=f"{resource} not found",
    )


def validation_error(message: str, field: str | None = None) -> APIError:
    return APIError(
        status_code=status.HTTP_400_BAD_REQUEST,
        code=ErrorCode.VALIDATION_FAILED,
        message=message,
        field=field,
    )


def duplicate_resource(message: str = "Resource already exists") -> APIError:
    return APIError(
        status_code=status.HTTP_409_CONFLICT,
        code=ErrorCode.RESOURCE_CONFLICT,
        message=message,
    )


def service_unavailable(service: str = "Service") -> APIError:
    return APIError(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        code=ErrorCode.SERVICE_UNAVAILABLE,
        message=f"{service} is temporarily unavailable",
    )


def path_traversal() -> APIError:
    return APIError(
        status_code=status.HTTP_400_BAD_REQUEST,
        code=ErrorCode.VALIDATION_PATH_TRAVERSAL,
        message="Invalid path: path traversal not allowed",
    )
