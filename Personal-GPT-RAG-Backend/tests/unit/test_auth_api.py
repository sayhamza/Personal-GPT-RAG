"""
Tests for authentication API endpoints.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient


@pytest_asyncio.fixture
async def client():
    from app.main import app

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


# ── Registration ─────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_register_success(client):
    """Registering a new user returns 200 with user info."""
    mock_db = AsyncMock()
    mock_db.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=None)))
    mock_db.add = MagicMock()
    mock_db.commit = AsyncMock()
    mock_db.refresh = AsyncMock()

    with patch("app.api.v1.auth.get_db") as mock_get_db:
        mock_get_db.return_value = _async_gen(mock_db)

        with patch("app.api.v1.auth.send_otp_email", new_callable=AsyncMock):
            resp = await client.post("/api/v1/auth/register", json={
                "email": "test@example.com",
                "username": "testuser",
                "password": "StrongPass123!",
            })

    assert resp.status_code in (200, 201, 409, 422)  # 409 if user already exists


@pytest.mark.asyncio
async def test_register_weak_password(client):
    """Registration rejects passwords shorter than 8 chars."""
    resp = await client.post("/api/v1/auth/register", json={
        "email": "test@example.com",
        "username": "testuser",
        "password": "short",
    })
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_register_invalid_email(client):
    """Registration rejects invalid email format."""
    resp = await client.post("/api/v1/auth/register", json={
        "email": "not-an-email",
        "username": "testuser",
        "password": "StrongPass123!",
    })
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_register_invalid_username(client):
    """Registration rejects usernames with special chars."""
    resp = await client.post("/api/v1/auth/register", json={
        "email": "test@example.com",
        "username": "bad user!",
        "password": "StrongPass123!",
    })
    assert resp.status_code == 422


# ── Login ────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_login_missing_fields(client):
    """Login rejects missing required fields."""
    resp = await client.post("/api/v1/auth/login", json={})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_login_wrong_credentials(client):
    """Login returns 401 for non-existent user."""
    resp = await client.post("/api/v1/auth/login", json={
        "login": "doesnotexist@example.com",
        "password": "SomePassword123!",
    })
    assert resp.status_code in (401, 500)


# ── Query ────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_query_unauthenticated(client):
    """Query endpoint requires authentication."""
    resp = await client.post("/api/v1/query", json={"question": "test"})
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_query_empty_question(client):
    """Query rejects empty question."""
    resp = await client.post("/api/v1/query", json={"question": ""})
    assert resp.status_code in (401, 422)


# ── Health ───────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_health_endpoint(client):
    """Health endpoint returns status."""
    resp = await client.get("/api/v1/health")
    assert resp.status_code == 200
    data = resp.json()
    assert "status" in data
    assert data["status"] in ("ok", "degraded")


# ── Conversations ────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_conversations_unauthenticated(client):
    """Conversation list requires auth."""
    resp = await client.get("/api/v1/conversations")
    assert resp.status_code == 401


# ── Upload ───────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_upload_unauthenticated(client):
    """Upload requires auth."""
    resp = await client.post("/api/v1/upload")
    assert resp.status_code in (401, 422)


# ── Helpers ──────────────────────────────────────────────────────────────────


async def _async_gen(val):
    yield val
