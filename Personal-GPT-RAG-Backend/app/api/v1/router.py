"""
API v1 router – aggregates all endpoints.
"""

from fastapi import APIRouter, Depends

from app.api.v1.auth import router as auth_router
from app.api.v1.chat import router as chat_router
from app.api.v1.conversations import router as conversations_router
from app.api.v1.health import router as health_router
from app.api.v1.ingest import router as ingest_router
from app.api.v1.users import router as users_router
from app.auth import get_verified_user

router = APIRouter(prefix="/api/v1")

router.include_router(auth_router)
router.include_router(users_router, dependencies=[Depends(get_verified_user)])
router.include_router(chat_router)
router.include_router(ingest_router)
router.include_router(conversations_router, dependencies=[Depends(get_verified_user)])
router.include_router(health_router)
