"""
SQLAlchemy async engine + session factory for MySQL (via aiomysql).
Handles connection pooling, charset, and table creation.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings


def _build_engine():
    s = get_settings()
    return create_async_engine(
        s.database_url,
        echo=False,
        pool_pre_ping=True,
        pool_size=s.mysql_pool_size,
        max_overflow=s.mysql_max_overflow,
        pool_recycle=s.mysql_pool_recycle,
        pool_timeout=30,
        connect_args={"charset": "utf8mb4"},
    )


engine = _build_engine()

# ── Session Factory ─────────────────────────────────────────────────────────
async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""
    pass


async def get_db() -> AsyncSession:
    """FastAPI dependency: yields an async DB session."""
    async with async_session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def init_db() -> None:
    """Create all tables if they don't exist. Called once on app startup."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def close_db() -> None:
    """Dispose of the engine connection pool. Called on app shutdown."""
    await engine.dispose()
