"""
Shared test fixtures for the Personal-GPT backend test suite.
Provides async test client, mock services, and DB session override.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient


# ── FastAPI test client ──────────────────────────────────────────────────────


@pytest_asyncio.fixture
async def client():
    """Async HTTP test client using the real app with mocked services."""
    from app.main import app

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


# ── Mock Services ────────────────────────────────────────────────────────────


@pytest.fixture
def mock_vector_store():
    """In-memory mock for VectorStore."""
    mock = AsyncMock()
    mock.is_connected = True
    mock.health_check = AsyncMock(return_value=True)
    mock.search_hybrid = AsyncMock(return_value=[])
    mock.upsert_chunks = AsyncMock(return_value=None)
    return mock


@pytest.fixture
def mock_graph_store():
    """In-memory mock for GraphStore."""
    mock = AsyncMock()
    mock.is_connected = True
    mock.health_check = AsyncMock(return_value=True)
    mock.get_related_chunks = AsyncMock(return_value=[])
    return mock


@pytest.fixture
def mock_llm_service():
    """In-memory mock for LLMService."""
    mock = MagicMock()
    mock.generate = AsyncMock(return_value="Test response")
    mock.generate_structured = AsyncMock(return_value={})
    return mock


@pytest.fixture
def mock_session_service():
    """In-memory mock for SessionService (Redis)."""
    mock = AsyncMock()
    mock.is_connected = True
    mock.health_check = AsyncMock(return_value=True)
    mock.get_history = AsyncMock(return_value=[])
    mock.save_message = AsyncMock(return_value=None)
    mock.cache_get = AsyncMock(return_value=None)
    mock.cache_set = AsyncMock(return_value=None)
    return mock


@pytest.fixture
def mock_embedder():
    """Mock embedder returning zero vectors."""
    mock = MagicMock()
    mock.embed_query = MagicMock(return_value=[0.0] * 1024)
    mock.embed_documents = MagicMock(return_value=[[0.0] * 1024])
    return mock


@pytest.fixture
def mock_reranker():
    """Mock reranker that passes through results unchanged."""
    mock = MagicMock()
    mock.rerank = MagicMock(side_effect=lambda q, docs, top_k=5: docs[:top_k])
    return mock
