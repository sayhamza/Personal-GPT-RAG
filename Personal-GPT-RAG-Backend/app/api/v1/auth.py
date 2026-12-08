"""
Authentication API endpoints – register, login, logout, refresh, OTP verification, Google OAuth.
"""

from __future__ import annotations

import re
import secrets
from datetime import datetime, timedelta

import structlog

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user, require_admin
from app.config import get_settings
from app.database import get_db
from app.models.db_models import APIKey, AuditLog, EmailOTP, User, UserSession
from app.auth.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_api_key,
    generate_csrf_token,
    hash_api_key,
    hash_password,
    hash_token,
    verify_password,
)
from app.services.external.email_service import generate_otp, hash_otp, send_otp_email

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/auth", tags=["Authentication"])

_settings = get_settings()

# ━━━ Request/Response Schemas ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


class RegisterRequest(BaseModel):
    email: EmailStr
    username: str = Field(min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_]+$")
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(default="", max_length=200)


class LoginRequest(BaseModel):
    login: str = Field(description="Email or username")
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: "UserResponse"


class UserResponse(BaseModel):
    id: str
    email: str
    username: str
    full_name: str
    role: str
    is_verified: bool
    auth_provider: str = "local"
    avatar_url: str = ""
    created_at: datetime

    class Config:
        from_attributes = True


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(default="", description="Required for local accounts, optional for Google-only users")
    new_password: str = Field(min_length=8, max_length=128)


class APIKeyCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    expires_days: int | None = Field(default=None, ge=1, le=365)


class VerifyOTPRequest(BaseModel):
    email: EmailStr
    otp: str = Field(min_length=6, max_length=6)


class ResendOTPRequest(BaseModel):
    email: EmailStr


class GoogleAuthRequest(BaseModel):
    credential: str = Field(description="Google ID token from frontend")


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    email: EmailStr
    otp: str = Field(min_length=6, max_length=6)
    new_password: str = Field(min_length=8, max_length=128)


class APIKeyResponse(BaseModel):
    id: str
    name: str
    key_prefix: str
    created_at: datetime
    last_used: datetime | None
    expires_at: datetime | None
    is_active: bool

    class Config:
        from_attributes = True


# ━━━ Helpers ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


def _set_auth_cookies(response: Response, access_token: str, refresh_token: str, csrf_token: str):
    """Set HTTP-only secure cookies for tokens."""
    _samesite = _settings.cookie_samesite
    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,
        secure=_settings.cookie_secure,
        samesite=_samesite,
        max_age=_settings.jwt_access_expire_minutes * 60,
        path="/",
        domain=_settings.cookie_domain or None,
    )
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        secure=_settings.cookie_secure,
        samesite=_samesite,
        max_age=_settings.jwt_refresh_expire_days * 86400,
        path="/api/v1/auth/refresh",
        domain=_settings.cookie_domain or None,
    )
    # CSRF token is NOT httpOnly – frontend reads it
    response.set_cookie(
        key="csrf_token",
        value=csrf_token,
        httponly=False,
        secure=_settings.cookie_secure,
        samesite=_samesite,
        max_age=_settings.jwt_access_expire_minutes * 60,
        path="/",
        domain=_settings.cookie_domain or None,
    )


def _validate_password_strength(password: str) -> str | None:
    """Returns error message if password is weak, None if OK."""
    if len(password) < 8:
        return "Password must be at least 8 characters"
    if not re.search(r"[A-Z]", password):
        return "Password must contain at least one uppercase letter"
    if not re.search(r"[a-z]", password):
        return "Password must contain at least one lowercase letter"
    if not re.search(r"\d", password):
        return "Password must contain at least one digit"
    return None


async def _log_audit(db: AsyncSession, user_id: str | None, action: str, request: Request, **kwargs):
    """Create an audit log entry."""
    log = AuditLog(
        user_id=user_id,
        action=action,
        resource=kwargs.get("resource", ""),
        details=kwargs.get("details", ""),
        ip_address=request.client.host if request.client else "",
        user_agent=request.headers.get("user-agent", "")[:500],
        status=kwargs.get("status", "success"),
    )
    db.add(log)
    await db.commit()


# ━━━ Endpoints ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register new user account",
    responses={
        400: {"description": "Weak password or validation error"},
        403: {"description": "Registration is disabled"},
        409: {"description": "Email or username already exists"},
        429: {"description": "Rate limit exceeded"},
    },
)
async def register(body: RegisterRequest, request: Request, db: AsyncSession = Depends(get_db)):
    """Register a new user account."""
    if not _settings.allow_registration:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Registration is disabled")

    # Validate password strength
    pwd_error = _validate_password_strength(body.password)
    if pwd_error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=pwd_error)

    # Check uniqueness
    existing = await db.execute(
        select(User).where((User.email == body.email) | (User.username == body.username))
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email or username already exists")

    # Create user (unverified)
    user = User(
        email=body.email,
        username=body.username,
        hashed_password=hash_password(body.password),
        full_name=body.full_name,
        role="user",
        is_active=True,
        is_verified=False,
        auth_provider="local",
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    # Send OTP for email verification
    otp = generate_otp()
    otp_record = EmailOTP(
        email=body.email,
        otp_hash=hash_otp(otp),
        purpose="verify_email",
        expires_at=datetime.utcnow() + timedelta(minutes=_settings.otp_expire_minutes),
    )
    db.add(otp_record)
    await db.commit()

    await send_otp_email(body.email, otp, purpose="verify_email")

    await _log_audit(db, user.id, "user_registered", request, resource=f"user:{user.id}")

    return UserResponse.model_validate(user)


@router.post(
    "/login",
    summary="Authenticate user",
    responses={
        401: {"description": "Invalid credentials"},
        403: {"description": "Account deactivated"},
        423: {"description": "Account temporarily locked"},
        429: {"description": "Rate limit exceeded"},
    },
)
async def login(body: LoginRequest, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    """Authenticate user and set auth cookies."""
    from app.models.db_models import LoginAttempt
    from app.errors import account_locked, invalid_credentials

    # ── Account lockout check (10 failed attempts in 15 min) ──
    _LOCKOUT_THRESHOLD = 10
    _LOCKOUT_WINDOW_MINUTES = 15
    lockout_cutoff = datetime.utcnow() - timedelta(minutes=_LOCKOUT_WINDOW_MINUTES)
    failed_count_result = await db.execute(
        select(func.count(LoginAttempt.id)).where(
            LoginAttempt.identifier == body.login,
            LoginAttempt.success == False,
            LoginAttempt.created_at > lockout_cutoff,
        )
    )
    failed_count = failed_count_result.scalar() or 0
    if failed_count >= _LOCKOUT_THRESHOLD:
        raise account_locked(_LOCKOUT_WINDOW_MINUTES)

    # Find user by email or username
    result = await db.execute(
        select(User).where((User.email == body.login) | (User.username == body.login))
    )
    user = result.scalar_one_or_none()

    if not user or not verify_password(body.password, user.hashed_password):
        # Record failed attempt
        db.add(LoginAttempt(
            identifier=body.login,
            ip_address=request.client.host if request.client else "",
            success=False,
        ))
        await db.commit()
        await _log_audit(db, None, "login_failed", request, details=f"login={body.login}", status="failure")
        raise invalid_credentials()

    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is deactivated")

    # Record successful attempt (clears lockout context)
    db.add(LoginAttempt(
        identifier=body.login,
        ip_address=request.client.host if request.client else "",
        success=True,
    ))

    # Generate tokens
    access_token = create_access_token(user.id, user.role)
    refresh_token = create_refresh_token(user.id)
    csrf_token = generate_csrf_token()

    # Store refresh token session in DB
    session = UserSession(
        user_id=user.id,
        refresh_token_hash=hash_token(refresh_token),
        device_info=request.headers.get("user-agent", "")[:500],
        ip_address=request.client.host if request.client else "",
        expires_at=datetime.utcnow() + timedelta(days=_settings.jwt_refresh_expire_days),
    )
    db.add(session)

    # Update last login
    user.last_login = datetime.utcnow()
    await db.commit()

    # Set cookies
    _set_auth_cookies(response, access_token, refresh_token, csrf_token)

    await _log_audit(db, user.id, "user_login", request)

    return TokenResponse(
        access_token=access_token,
        expires_in=_settings.jwt_access_expire_minutes * 60,
        user=UserResponse.model_validate(user),
    )


# ━━━ Email OTP Verification ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


@router.post("/verify-otp")
async def verify_otp(body: VerifyOTPRequest, request: Request, db: AsyncSession = Depends(get_db)):
    """Verify email OTP code to activate account."""
    # Find latest unused OTP for this email
    result = await db.execute(
        select(EmailOTP).where(
            EmailOTP.email == body.email,
            EmailOTP.purpose == "verify_email",
            EmailOTP.is_used == False,
        ).order_by(EmailOTP.created_at.desc()).limit(1)
    )
    otp_record = result.scalar_one_or_none()

    if not otp_record:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No pending verification found")

    # Check expiry
    if otp_record.expires_at < datetime.utcnow():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="OTP has expired. Request a new one.")

    # Check max attempts (prevent brute force)
    if otp_record.attempts >= 5:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many attempts. Request a new OTP.")

    # Verify OTP
    otp_record.attempts += 1
    if hash_otp(body.otp) != otp_record.otp_hash:
        await db.commit()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid OTP code")

    # Mark OTP as used
    otp_record.is_used = True

    # Activate user
    result = await db.execute(select(User).where(User.email == body.email))
    user = result.scalar_one_or_none()
    if user:
        user.is_verified = True

    await db.commit()
    await _log_audit(db, user.id if user else None, "email_verified", request)

    return {"message": "Email verified successfully", "is_verified": True}


@router.post("/resend-otp")
async def resend_otp(body: ResendOTPRequest, request: Request, db: AsyncSession = Depends(get_db)):
    """Resend OTP code to email."""
    # Check user exists and is not already verified
    result = await db.execute(select(User).where(User.email == body.email))
    user = result.scalar_one_or_none()

    if not user:
        # Don't reveal whether email exists
        return {"message": "If an account exists with this email, a new OTP has been sent."}

    if user.is_verified:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email is already verified")

    # Rate limit: max 1 OTP per 10 seconds
    result = await db.execute(
        select(EmailOTP).where(
            EmailOTP.email == body.email,
            EmailOTP.created_at > datetime.utcnow() - timedelta(seconds=10),
        ).limit(1)
    )
    if result.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Please wait 10 seconds before requesting a new OTP")

    # Generate and send new OTP
    otp = generate_otp()
    otp_record = EmailOTP(
        email=body.email,
        otp_hash=hash_otp(otp),
        purpose="verify_email",
        expires_at=datetime.utcnow() + timedelta(minutes=_settings.otp_expire_minutes),
    )
    db.add(otp_record)
    await db.commit()

    await send_otp_email(body.email, otp, purpose="verify_email")

    return {"message": "If an account exists with this email, a new OTP has been sent."}


# ━━━ Forgot / Reset Password ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


@router.post("/forgot-password")
async def forgot_password(body: ForgotPasswordRequest, request: Request, db: AsyncSession = Depends(get_db)):
    """Send a password reset OTP to the user's email."""
    # Always return success to not reveal if email exists
    result = await db.execute(select(User).where(User.email == body.email))
    user = result.scalar_one_or_none()

    if not user:
        return {"message": "If an account exists with this email, a reset code has been sent."}

    # Rate limit: max 1 OTP per 10 seconds
    result = await db.execute(
        select(EmailOTP).where(
            EmailOTP.email == body.email,
            EmailOTP.purpose == "reset_password",
            EmailOTP.created_at > datetime.utcnow() - timedelta(seconds=10),
        ).limit(1)
    )
    if result.scalar_one_or_none():
        return {"message": "If an account exists with this email, a reset code has been sent."}

    otp = generate_otp()
    otp_record = EmailOTP(
        email=body.email,
        otp_hash=hash_otp(otp),
        purpose="reset_password",
        expires_at=datetime.utcnow() + timedelta(minutes=_settings.otp_expire_minutes),
    )
    db.add(otp_record)
    await db.commit()

    await send_otp_email(body.email, otp, purpose="reset_password")
    await _log_audit(db, user.id, "password_reset_requested", request)

    return {"message": "If an account exists with this email, a reset code has been sent."}


@router.post("/verify-reset-otp")
async def verify_reset_otp(body: VerifyOTPRequest, db: AsyncSession = Depends(get_db)):
    """Verify a reset OTP without consuming it, so the user can proceed to set a new password."""
    result = await db.execute(
        select(EmailOTP).where(
            EmailOTP.email == body.email,
            EmailOTP.purpose == "reset_password",
            EmailOTP.is_used == False,
        ).order_by(EmailOTP.created_at.desc()).limit(1)
    )
    otp_record = result.scalar_one_or_none()

    if not otp_record:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No pending reset found. Request a new code.")

    if otp_record.expires_at < datetime.utcnow():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Code has expired. Request a new one.")

    if otp_record.attempts >= 5:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many attempts. Request a new code.")

    otp_record.attempts += 1
    if hash_otp(body.otp) != otp_record.otp_hash:
        await db.commit()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid code")

    # OTP is valid – don't mark as used yet, that happens on actual password reset
    await db.commit()
    return {"message": "OTP verified successfully"}


@router.post("/reset-password")
async def reset_password(body: ResetPasswordRequest, request: Request, db: AsyncSession = Depends(get_db)):
    """Reset password using OTP code."""
    # Find latest unused OTP for reset_password
    result = await db.execute(
        select(EmailOTP).where(
            EmailOTP.email == body.email,
            EmailOTP.purpose == "reset_password",
            EmailOTP.is_used == False,
        ).order_by(EmailOTP.created_at.desc()).limit(1)
    )
    otp_record = result.scalar_one_or_none()

    if not otp_record:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No pending reset found. Request a new code.")

    if otp_record.expires_at < datetime.utcnow():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Code has expired. Request a new one.")

    if otp_record.attempts >= 5:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many attempts. Request a new code.")

    otp_record.attempts += 1
    if hash_otp(body.otp) != otp_record.otp_hash:
        await db.commit()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid code")

    # Mark OTP as used and update password
    otp_record.is_used = True

    # Validate new password strength
    pwd_error = _validate_password_strength(body.new_password)
    if pwd_error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=pwd_error)

    result = await db.execute(select(User).where(User.email == body.email))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Account not found")

    user.hashed_password = hash_password(body.new_password)
    if not user.is_verified:
        user.is_verified = True  # Verifying email via reset also verifies account

    await db.commit()
    await _log_audit(db, user.id, "password_reset_completed", request)

    return {"message": "Password reset successfully. You can now sign in."}


# ━━━ Google OAuth ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


@router.post("/google")
async def google_auth(
    body: GoogleAuthRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """Authenticate via Google OAuth (verify ID token from frontend)."""
    import httpx

    # Verify the Google ID token
    google_user = await _verify_google_token(body.credential)
    if not google_user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Google token")

    email = google_user["email"]
    google_id = google_user["sub"]

    # Check if user already exists (by google_id or email)
    result = await db.execute(
        select(User).where((User.google_id == google_id) | (User.email == email))
    )
    user = result.scalar_one_or_none()

    if user:
        # Existing user – link Google and sync profile data
        if not user.google_id:
            user.google_id = google_id
        if user.auth_provider == "local":
            user.auth_provider = "google"
        if not user.is_verified:
            user.is_verified = True  # Google-verified email
        # Always sync name and avatar from Google
        if google_user.get("name") and not user.full_name:
            user.full_name = google_user["name"]
        if google_user.get("picture"):
            user.avatar_url = google_user["picture"]
    else:
        # New user – auto-register via Google
        if not _settings.allow_registration:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Registration is disabled")

        # Generate a unique username from email
        base_username = email.split("@")[0][:40]
        username = base_username
        counter = 1
        while True:
            existing = await db.execute(select(User).where(User.username == username))
            if not existing.scalar_one_or_none():
                break
            username = f"{base_username}_{counter}"
            counter += 1

        user = User(
            email=email,
            username=username,
            hashed_password=hash_password(secrets.token_urlsafe(32)),  # random password (won't be used)
            full_name=google_user.get("name", ""),
            role="user",
            is_active=True,
            is_verified=True,  # Google-verified
            auth_provider="google",
            google_id=google_id,
            avatar_url=google_user.get("picture", ""),
        )
        db.add(user)

    # Generate tokens
    user.last_login = datetime.utcnow()
    await db.commit()
    await db.refresh(user)

    access_token = create_access_token(user.id, user.role)
    refresh_token = create_refresh_token(user.id)
    csrf_token = generate_csrf_token()

    session = UserSession(
        user_id=user.id,
        refresh_token_hash=hash_token(refresh_token),
        device_info=request.headers.get("user-agent", "")[:500],
        ip_address=request.client.host if request.client else "",
        expires_at=datetime.utcnow() + timedelta(days=_settings.jwt_refresh_expire_days),
    )
    db.add(session)
    await db.commit()

    _set_auth_cookies(response, access_token, refresh_token, csrf_token)
    await _log_audit(db, user.id, "google_login", request)

    return TokenResponse(
        access_token=access_token,
        expires_in=_settings.jwt_access_expire_minutes * 60,
        user=UserResponse.model_validate(user),
    )


async def _verify_google_token(token: str) -> dict | None:
    """Verify Google ID token via Google's tokeninfo endpoint."""
    import httpx

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(
                "https://oauth2.googleapis.com/tokeninfo",
                params={"id_token": token},
            )
            if resp.status_code != 200:
                return None

            payload = resp.json()

            # Verify the token is issued for our client
            if payload.get("aud") != _settings.google_oauth_client_id:
                return None

            # Ensure email is verified
            if payload.get("email_verified") != "true" and payload.get("email_verified") is not True:
                return None

            return payload
    except Exception:
        return None


@router.post("/refresh", include_in_schema=False)
async def refresh_token(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """Refresh access token using refresh token cookie."""
    token = request.cookies.get("refresh_token")
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="No refresh token")

    payload = decode_token(token)
    if not payload or payload.get("type") != "refresh":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")

    # Check session in DB
    token_hash = hash_token(token)
    result = await db.execute(
        select(UserSession).where(
            UserSession.refresh_token_hash == token_hash,
        )
    )
    session = result.scalar_one_or_none()

    # ── Refresh token reuse detection ──
    # If session is already revoked, this token was stolen or replayed.
    # Revoke ALL user sessions as a security measure.
    if session and session.is_revoked:
        logger.warning(
            "refresh_token_reuse_detected",
            user_id=session.user_id,
            ip=request.client.host if request.client else "",
        )
        # Revoke all sessions for this user (potential token theft)
        all_sessions = await db.execute(
            select(UserSession).where(
                UserSession.user_id == session.user_id,
                UserSession.is_revoked == False,
            )
        )
        for s in all_sessions.scalars().all():
            s.is_revoked = True
        await db.commit()
        await _log_audit(db, session.user_id, "refresh_token_reuse_detected", request, status="security")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Security alert: session invalidated. Please log in again.",
        )

    if not session or session.expires_at < datetime.utcnow():
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired or revoked")

    # Fetch user
    result = await db.execute(select(User).where(User.id == payload["sub"], User.is_active == True))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")

    # Rotate refresh token (invalidate old, create new)
    session.is_revoked = True
    new_refresh = create_refresh_token(user.id)
    new_session = UserSession(
        user_id=user.id,
        refresh_token_hash=hash_token(new_refresh),
        device_info=session.device_info,
        ip_address=request.client.host if request.client else "",
        expires_at=datetime.utcnow() + timedelta(days=_settings.jwt_refresh_expire_days),
    )
    db.add(new_session)
    await db.commit()

    # New tokens
    new_access = create_access_token(user.id, user.role)
    csrf_token = generate_csrf_token()
    _set_auth_cookies(response, new_access, new_refresh, csrf_token)

    return {"access_token": new_access, "expires_in": _settings.jwt_access_expire_minutes * 60}


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Logout – revoke refresh session and clear cookies."""
    # Revoke the refresh session
    token = request.cookies.get("refresh_token")
    if token:
        token_hash = hash_token(token)
        result = await db.execute(
            select(UserSession).where(UserSession.refresh_token_hash == token_hash)
        )
        session = result.scalar_one_or_none()
        if session:
            session.is_revoked = True
            await db.commit()

    # Clear cookies
    response.delete_cookie("access_token", path="/")
    response.delete_cookie("refresh_token", path="/api/v1/auth/refresh")
    response.delete_cookie("csrf_token", path="/")

    await _log_audit(db, current_user.id, "user_logout", request)

    return {"message": "Logged out successfully"}


@router.post("/logout-all", include_in_schema=False)
async def logout_all_sessions(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Revoke all user sessions (logout everywhere)."""
    result = await db.execute(
        select(UserSession).where(UserSession.user_id == current_user.id, UserSession.is_revoked == False)
    )
    sessions = result.scalars().all()
    for s in sessions:
        s.is_revoked = True
    await db.commit()

    response.delete_cookie("access_token", path="/")
    response.delete_cookie("refresh_token", path="/api/v1/auth/refresh")
    response.delete_cookie("csrf_token", path="/")

    await _log_audit(db, current_user.id, "logout_all_sessions", request)

    return {"message": f"Revoked {len(sessions)} session(s)"}


@router.get("/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_user)):
    """Get current authenticated user profile."""
    return UserResponse.model_validate(current_user)


class UpdateProfileRequest(BaseModel):
    full_name: str | None = Field(default=None, max_length=200)
    email: EmailStr | None = None


@router.put("/me")
async def update_profile(
    body: UpdateProfileRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Update user profile (full_name, email)."""
    if body.full_name is not None:
        current_user.full_name = body.full_name
    if body.email is not None:
        # Check uniqueness
        existing = await db.execute(
            select(User).where(User.email == body.email, User.id != current_user.id)
        )
        if existing.scalar_one_or_none():
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already in use")
        current_user.email = body.email
    await db.commit()
    await db.refresh(current_user)
    return UserResponse.model_validate(current_user)


@router.post("/change-password", include_in_schema=False)
async def change_password(
    body: ChangePasswordRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Change user password (requires current password for local accounts)."""
    # Google-only users never set a password – allow them to set one without current_password
    is_google_only = current_user.auth_provider == "google" and not body.current_password
    if not is_google_only:
        if not body.current_password:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is required")
        if not verify_password(body.current_password, current_user.hashed_password):
            await _log_audit(db, current_user.id, "password_change_failed", request, status="failure")
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")

    pwd_error = _validate_password_strength(body.new_password)
    if pwd_error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=pwd_error)

    current_user.hashed_password = hash_password(body.new_password)
    await db.commit()

    await _log_audit(db, current_user.id, "password_changed", request)

    return {"message": "Password changed successfully"}


# ━━━ API Key Management ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


@router.post("/api-keys", status_code=status.HTTP_201_CREATED)
async def create_api_key_endpoint(
    body: APIKeyCreateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Create a new API key. The key is returned only once."""
    raw_key = generate_api_key()
    expires_at = None
    if body.expires_days:
        expires_at = datetime.utcnow() + timedelta(days=body.expires_days)

    api_key = APIKey(
        user_id=current_user.id,
        key_hash=hash_api_key(raw_key),
        key_prefix=raw_key[:12],
        name=body.name,
        expires_at=expires_at,
    )
    db.add(api_key)
    await db.commit()
    await db.refresh(api_key)

    await _log_audit(db, current_user.id, "api_key_created", request, resource=f"key:{api_key.id}")

    return {"id": api_key.id, "key": raw_key, "name": api_key.name, "expires_at": expires_at}


@router.get("/api-keys", response_model=list[APIKeyResponse])
async def list_api_keys(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List all API keys for the current user."""
    result = await db.execute(select(APIKey).where(APIKey.user_id == current_user.id))
    return [APIKeyResponse.model_validate(k) for k in result.scalars().all()]


@router.delete("/api-keys/{key_id}")
async def revoke_api_key(
    key_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Revoke (deactivate) an API key."""
    result = await db.execute(
        select(APIKey).where(APIKey.id == key_id, APIKey.user_id == current_user.id)
    )
    api_key = result.scalar_one_or_none()
    if not api_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found")

    api_key.is_active = False
    await db.commit()

    await _log_audit(db, current_user.id, "api_key_revoked", request, resource=f"key:{key_id}")

    return {"message": "API key revoked"}


# ━━━ Admin Endpoints ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


@router.get("/users", response_model=list[UserResponse], include_in_schema=False)
async def list_users(
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    """Admin: list all users."""
    result = await db.execute(select(User))
    return [UserResponse.model_validate(u) for u in result.scalars().all()]


@router.put("/users/{user_id}/role", include_in_schema=False)
async def update_user_role(
    user_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Admin: update a user's role."""
    body = await request.json()
    role = body.get("role", "user")
    if role not in ("user", "admin"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid role")

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    user.role = role
    await db.commit()

    await _log_audit(db, admin.id, "role_updated", request, resource=f"user:{user_id}", details=f"role={role}")

    return {"message": f"User role updated to {role}"}


@router.put("/users/{user_id}/deactivate", include_in_schema=False)
async def deactivate_user(
    user_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Admin: deactivate a user account."""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    user.is_active = False
    await db.commit()

    await _log_audit(db, admin.id, "user_deactivated", request, resource=f"user:{user_id}")

    return {"message": "User deactivated"}
