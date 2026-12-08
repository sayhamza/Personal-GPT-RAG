"""
Health check endpoints â€“ liveness, readiness, and detailed status.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter
from pydantic import BaseModel

from app.dependencies import get_graph_store, get_session_service, get_vector_store
from app.models.schemas import HealthResponse

import structlog

logger = structlog.get_logger(__name__)

router = APIRouter(tags=["health"], include_in_schema=False)


async def _check_with_timeout(coro, timeout: float = 3.0) -> bool:
    """Run a health check with a timeout to avoid hanging."""
    try:
        return await asyncio.wait_for(coro, timeout=timeout)
    except (asyncio.TimeoutError, Exception):
        return False


async def _check_mysql() -> bool:
    """Verify MySQL connectivity via a lightweight SELECT 1."""
    try:
        from app.database import get_db

        async for db in get_db():
            from sqlalchemy import text

            await db.execute(text("SELECT 1"))
            return True
    except Exception:
        return False


async def _check_llm() -> bool:
    """Verify LLM provider is reachable with a minimal request."""
    try:
        from app.dependencies import get_llm_service

        llm = get_llm_service()
        # Use a minimal completion to test connectivity
        await asyncio.wait_for(
            llm.generate("You are a health check.", "Reply OK", max_tokens=5),
            timeout=10.0,
        )
        return True
    except Exception as e:
        logger.warning("llm_health_check_failed", error=str(e))
        return False


async def _check_celery() -> bool:
    """Verify Celery worker is responsive via ping."""
    try:
        from app.workers.celery_app import celery_app

        result = celery_app.control.ping(timeout=3.0)
        return bool(result)
    except Exception:
        return False


# â”€â”€ Liveness Probe â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€


@router.get("/livez")
async def liveness():
    """Liveness probe â€“ app is running (not deadlocked). Use for K8s liveness."""
    return {"status": "alive"}


# â”€â”€ Readiness Probe â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€


class ReadinessResponse(BaseModel):
    status: str  # "ready" | "degraded" | "not_ready"
    mysql: bool = False
    redis: bool = False
    qdrant: bool = False


@router.get("/readyz", response_model=ReadinessResponse)
async def readiness():
    """Readiness probe – core dependencies are up. Use for K8s readiness."""
    mysql_ok = await _check_with_timeout(_check_mysql())
    redis_ok = False
    qdrant_ok = False
    try:
        ss = await get_session_service()
        redis_ok = await _check_with_timeout(ss.health_check())
    except Exception:
        pass
    try:
        qdrant_ok = await _check_qdrant()
    except Exception:
        pass

    # Core services (mysql + redis) must be up; qdrant degraded is acceptable
    core_ready = mysql_ok and redis_ok
    if not core_ready:
        status_str = "not_ready"
    elif not qdrant_ok:
        status_str = "degraded"
    else:
        status_str = "ready"

    return ReadinessResponse(
        status=status_str,
        mysql=mysql_ok,
        redis=redis_ok,
        qdrant=qdrant_ok,
    )


# â”€â”€ Full Health Check â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€


class FullHealthResponse(HealthResponse):
    llm: bool = False
    celery: bool = False


@router.get("/health", response_model=FullHealthResponse)
async def health_check():
    """Detailed health check of all backing services."""
    checks = await asyncio.gather(
        _check_with_timeout(_check_mysql()),
        _check_redis(),
        _check_qdrant(),
        _check_neo4j(),
        _check_with_timeout(_check_llm(), timeout=15.0),
        asyncio.to_thread(_check_celery_sync),
        return_exceptions=True,
    )

    mysql_ok = checks[0] if isinstance(checks[0], bool) else False
    redis_ok = checks[1] if isinstance(checks[1], bool) else False
    qdrant_ok = checks[2] if isinstance(checks[2], bool) else False
    neo4j_ok = checks[3] if isinstance(checks[3], bool) else False
    llm_ok = checks[4] if isinstance(checks[4], bool) else False
    celery_ok = checks[5] if isinstance(checks[5], bool) else False

    all_core = mysql_ok and redis_ok and qdrant_ok
    overall = "ok" if all_core and neo4j_ok and llm_ok else "degraded"

    return FullHealthResponse(
        status=overall,
        qdrant=qdrant_ok,
        neo4j=neo4j_ok,
        redis=redis_ok,
        mysql=mysql_ok,
        llm=llm_ok,
        celery=celery_ok,
    )


async def _check_redis() -> bool:
    try:
        ss = await get_session_service()
        return await _check_with_timeout(ss.health_check())
    except Exception:
        return False


async def _check_qdrant() -> bool:
    try:
        vs = await get_vector_store()
        return await _check_with_timeout(vs.health_check(), timeout=5.0)
    except Exception:
        return False


async def _check_neo4j() -> bool:
    try:
        gs = await get_graph_store()
        return await _check_with_timeout(gs.health_check())
    except Exception:
        return False


def _check_celery_sync() -> bool:
    """Synchronous celery check (run in thread via asyncio.to_thread)."""
    try:
        from app.workers.celery_app import celery_app

        result = celery_app.control.ping(timeout=3.0)
        return bool(result)
    except Exception:
        return False
