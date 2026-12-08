"""
User management endpoints – preferences, audit log, usage stats.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_verified_user, require_admin
from app.database import get_db
from app.models.db_models import AuditLog, User, UserPreferences, UserSession

router = APIRouter(prefix="/users", tags=["Users"])


# ━━━ Schemas ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


class PreferencesResponse(BaseModel):
    theme: str
    language: str
    font_size: str
    show_reasoning: bool
    streaming_enabled: bool
    notifications_enabled: bool
    max_chat_history: int

    class Config:
        from_attributes = True


class PreferencesUpdateRequest(BaseModel):
    theme: str | None = None
    language: str | None = None
    font_size: str | None = None
    show_reasoning: bool | None = None
    streaming_enabled: bool | None = None
    notifications_enabled: bool | None = None
    max_chat_history: int | None = None


class AuditLogResponse(BaseModel):
    id: int
    action: str
    resource: str
    details: str
    ip_address: str
    status: str
    created_at: datetime

    class Config:
        from_attributes = True


# ━━━ Preferences ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


@router.get("/me/preferences", response_model=PreferencesResponse)
async def get_preferences(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_verified_user),
):
    """Get current user's preferences."""
    result = await db.execute(
        select(UserPreferences).where(UserPreferences.user_id == current_user.id)
    )
    prefs = result.scalar_one_or_none()

    if not prefs:
        # Create default preferences
        prefs = UserPreferences(user_id=current_user.id)
        db.add(prefs)
        await db.commit()
        await db.refresh(prefs)

    return PreferencesResponse.model_validate(prefs)


@router.put("/me/preferences", response_model=PreferencesResponse)
async def update_preferences(
    body: PreferencesUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_verified_user),
):
    """Update current user's preferences."""
    result = await db.execute(
        select(UserPreferences).where(UserPreferences.user_id == current_user.id)
    )
    prefs = result.scalar_one_or_none()

    if not prefs:
        prefs = UserPreferences(user_id=current_user.id)
        db.add(prefs)

    # Update only provided fields
    update_data = body.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        if value is not None:
            setattr(prefs, key, value)

    await db.commit()
    await db.refresh(prefs)

    return PreferencesResponse.model_validate(prefs)


# ━━━ Audit Log ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


@router.get("/me/audit-log", response_model=list[AuditLogResponse])
async def get_user_audit_log(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_verified_user),
):
    """Get audit log for the current user."""
    offset = (page - 1) * page_size
    result = await db.execute(
        select(AuditLog)
        .where(AuditLog.user_id == current_user.id)
        .order_by(AuditLog.created_at.desc())
        .offset(offset)
        .limit(page_size)
    )
    logs = result.scalars().all()
    return [AuditLogResponse.model_validate(log) for log in logs]


@router.get("/admin/audit-log", response_model=list[AuditLogResponse], include_in_schema=False)
async def get_admin_audit_log(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    action: str | None = None,
    user_id: str | None = None,
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    """Admin: get full audit log with optional filters."""
    query = select(AuditLog).order_by(AuditLog.created_at.desc())
    if action:
        query = query.where(AuditLog.action == action)
    if user_id:
        query = query.where(AuditLog.user_id == user_id)

    offset = (page - 1) * page_size
    result = await db.execute(query.offset(offset).limit(page_size))
    logs = result.scalars().all()
    return [AuditLogResponse.model_validate(log) for log in logs]


# ━━━ Usage Stats ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


@router.get("/me/stats")
async def get_user_stats(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_verified_user),
):
    """Get usage statistics for the current user."""
    # Count active sessions
    sessions_result = await db.execute(
        select(func.count(UserSession.id)).where(
            UserSession.user_id == current_user.id,
            UserSession.is_revoked == False,
            UserSession.expires_at > datetime.now(timezone.utc),
        )
    )
    active_sessions = sessions_result.scalar()

    # Count audit actions in last 24h
    from datetime import timedelta
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    actions_result = await db.execute(
        select(func.count(AuditLog.id)).where(
            AuditLog.user_id == current_user.id,
            AuditLog.created_at > since,
        )
    )
    actions_24h = actions_result.scalar()

    # Query count (chat queries)
    queries_result = await db.execute(
        select(func.count(AuditLog.id)).where(
            AuditLog.user_id == current_user.id,
            AuditLog.action == "chat_query",
        )
    )
    total_queries = queries_result.scalar()

    return {
        "user_id": current_user.id,
        "username": current_user.username,
        "role": current_user.role,
        "active_sessions": active_sessions,
        "actions_last_24h": actions_24h,
        "total_queries": total_queries,
        "member_since": current_user.created_at.isoformat() if current_user.created_at else None,
        "last_login": current_user.last_login.isoformat() if current_user.last_login else None,
    }


@router.get("/admin/stats", include_in_schema=False)
async def get_admin_stats(
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    """Admin: get system-wide usage stats."""
    total_users = (await db.execute(select(func.count(User.id)))).scalar()
    active_users = (await db.execute(select(func.count(User.id)).where(User.is_active == True))).scalar()

    from datetime import timedelta
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    active_sessions = (await db.execute(
        select(func.count(UserSession.id)).where(
            UserSession.is_revoked == False,
            UserSession.expires_at > datetime.now(timezone.utc),
        )
    )).scalar()

    actions_24h = (await db.execute(
        select(func.count(AuditLog.id)).where(AuditLog.created_at > since)
    )).scalar()

    return {
        "total_users": total_users,
        "active_users": active_users,
        "active_sessions": active_sessions,
        "actions_last_24h": actions_24h,
    }
