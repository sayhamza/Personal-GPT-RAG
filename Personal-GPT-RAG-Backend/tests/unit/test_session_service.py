"""
Tests for SessionService â€“ Redis â†” MySQL fallback behavior.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio

from app.models.schemas import ChatMessage, Conversation, MessageRole


@pytest.fixture
def mock_redis():
    """Mock Redis client."""
    r = AsyncMock()
    r.ping = AsyncMock(return_value=True)
    r.get = AsyncMock(return_value=None)
    r.set = AsyncMock()
    r.delete = AsyncMock()
    r.sadd = AsyncMock()
    r.srem = AsyncMock()
    r.smembers = AsyncMock(return_value=set())
    return r


@pytest_asyncio.fixture
async def session_service(mock_redis):
    """SessionService with mocked Redis."""
    with patch("app.services.session_service.aioredis") as mock_aioredis:
        mock_aioredis.from_url.return_value = mock_redis

        from app.services.stores.session_service import SessionService
        from app.config import get_settings

        svc = SessionService(get_settings())
        await svc.initialize()
        return svc


# â”€â”€ Redis connected tests â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€


@pytest.mark.asyncio
async def test_save_conversation_writes_to_redis(session_service, mock_redis):
    conv = Conversation(id="conv-1", title="Test")
    await session_service.save_conversation("user-1", conv)

    mock_redis.set.assert_called_once()
    mock_redis.sadd.assert_called_once()


@pytest.mark.asyncio
async def test_get_conversation_cache_hit(session_service, mock_redis):
    conv = Conversation(id="conv-1", title="Cached")
    mock_redis.get.return_value = conv.model_dump_json()

    result = await session_service.get_conversation("user-1", "conv-1")
    assert result is not None
    assert result.title == "Cached"


@pytest.mark.asyncio
async def test_delete_conversation_cleans_redis(session_service, mock_redis):
    with patch("app.services.session_service.async_session_factory") as mock_sf:
        mock_db = AsyncMock()
        mock_db.execute = AsyncMock()
        mock_db.commit = AsyncMock()
        mock_sf.return_value.__aenter__ = AsyncMock(return_value=mock_db)
        mock_sf.return_value.__aexit__ = AsyncMock()

        await session_service.delete_conversation("user-1", "conv-1")

    mock_redis.delete.assert_called_once()
    mock_redis.srem.assert_called_once()


@pytest.mark.asyncio
async def test_append_message_creates_conversation(session_service, mock_redis):
    msg = ChatMessage(role=MessageRole.USER, content="Hello world")

    with patch.object(session_service, "_persist_message_to_db", new_callable=AsyncMock):
        conv = await session_service.append_message("user-1", "conv-new", msg)

    assert conv.id == "conv-new"
    assert len(conv.messages) == 1
    assert conv.title != "New Chat"  # auto-titled from first message


@pytest.mark.asyncio
async def test_append_message_auto_titles_from_first_user_message(session_service, mock_redis):
    msg = ChatMessage(role=MessageRole.USER, content="What is the meaning of life?")

    with patch.object(session_service, "_persist_message_to_db", new_callable=AsyncMock):
        conv = await session_service.append_message("user-1", "conv-t", msg)

    assert "What" in conv.title


# â”€â”€ Redis disconnected tests â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€


@pytest.mark.asyncio
async def test_save_conversation_noop_when_redis_down():
    """save_conversation should not crash when Redis is unavailable."""
    from app.services.stores.session_service import SessionService
    from app.config import get_settings

    svc = SessionService(get_settings())
    svc._connected = False
    svc._redis = None

    conv = Conversation(id="conv-1", title="Test")
    await svc.save_conversation("user-1", conv)  # should not raise


@pytest.mark.asyncio
async def test_get_cached_response_returns_none_when_redis_down():
    from app.services.stores.session_service import SessionService
    from app.config import get_settings

    svc = SessionService(get_settings())
    svc._connected = False
    svc._redis = None

    result = await svc.get_cached_response("some-hash")
    assert result is None


@pytest.mark.asyncio
async def test_cache_response_noop_when_redis_down():
    from app.services.stores.session_service import SessionService
    from app.config import get_settings

    svc = SessionService(get_settings())
    svc._connected = False
    svc._redis = None

    await svc.cache_response("hash", "value")  # should not raise


# â”€â”€ Cache operations â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€


@pytest.mark.asyncio
async def test_cache_round_trip(session_service, mock_redis):
    mock_redis.get.return_value = "cached answer"

    result = await session_service.get_cached_response("q-hash")
    assert result == "cached answer"

    await session_service.cache_response("q-hash", "new answer")
    mock_redis.set.assert_called()
