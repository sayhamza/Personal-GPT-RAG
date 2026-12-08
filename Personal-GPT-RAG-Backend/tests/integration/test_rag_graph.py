"""
Integration tests for the LangGraph RAG pipeline.
Tests graph-level behavior: routing, cache hits, no-results fallback.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, PropertyMock, patch

import pytest

from app.core.decomposer import DecomposedQuery
from app.core.generator import GenerationResult
from app.core.rag_graph import RAGGraph, build_rag_graph
from app.core.verifier import VerificationResult
from app.models.schemas import (
    ChunkMetadata,
    Citation,
    DocumentChunk,
    Language,
    QueryResponse,
)


# ── Fixtures ─────────────────────────────────────────────────

def _make_mock_services(
    *,
    retrieval_available: bool = True,
    cache_response: str | None = None,
    chunks: list | None = None,
    refined: list | None = None,
):
    """Build a full set of mock services for graph construction."""
    cfg = MagicMock()
    cfg.retrieval_top_k = 20
    cfg.rerank_top_k = 5
    cfg.confidence_threshold = 0.7

    vector_store = MagicMock()
    type(vector_store).is_connected = PropertyMock(return_value=retrieval_available)

    graph_store = MagicMock() if retrieval_available else None

    llm_service = MagicMock()
    llm_service.decompose_query = AsyncMock(return_value=["sub1"])
    llm_service.generate = AsyncMock(return_value="Generated answer [Book: \"TestBook\", Page: 1]")
    llm_service.compress_context = AsyncMock(return_value="compressed")

    embedder = MagicMock()
    embedder.embed_query = MagicMock(return_value=[0.1] * 1024)

    reranker = MagicMock()

    session_service = AsyncMock()
    session_service.get_cached_response = AsyncMock(return_value=cache_response)
    session_service.cache_response = AsyncMock()
    session_service.append_message = AsyncMock()

    return {
        "config": cfg,
        "vector_store": vector_store,
        "graph_store": graph_store,
        "llm_service": llm_service,
        "embedder": embedder,
        "reranker": reranker,
        "session_service": session_service,
    }


def _build_graph_with_mocks(**kwargs) -> RAGGraph:
    """Build a RAGGraph using mocked services."""
    svc = _make_mock_services(**kwargs)

    # Patch stage classes to avoid real initialization
    with patch("app.core.rag_graph.GraphBuilder"), \
         patch("app.core.rag_graph.HybridRetriever") as MockRetriever, \
         patch("app.core.rag_graph.Refiner") as MockRefiner, \
         patch("app.core.rag_graph.Verifier") as MockVerifier, \
         patch("app.core.rag_graph.QueryDecomposer") as MockDecomposer, \
         patch("app.core.rag_graph.Generator") as MockGenerator:

        # Configure mocks
        decomposed = DecomposedQuery(
            original_query="test",
            language=Language.ENGLISH,
            sub_questions=["sub1"],
            english_query="test",
            english_sub_questions=["sub1"],
        )
        MockDecomposer.return_value.decompose = AsyncMock(return_value=decomposed)

        chunks = kwargs.get("chunks", [
            DocumentChunk(
                id="c1",
                text="Test chunk",
                metadata=ChunkMetadata(book_title="TestBook", page_number=1),
                score=0.9,
            )
        ])
        MockRetriever.return_value.retrieve = AsyncMock(return_value=chunks)

        refined = kwargs.get("refined", chunks)
        MockRefiner.return_value.refine = AsyncMock(return_value=refined)

        gen_result = GenerationResult(
            answer='Answer [Book: "TestBook", Page: 1]',
            citations=[Citation(book_title="TestBook", page_number=1)],
            source_chunks=refined,
        )
        MockGenerator.return_value.generate = AsyncMock(return_value=gen_result)

        verification = VerificationResult(
            original_answer=gen_result.answer,
            verified_answer=gen_result.answer,
            confidence=0.95,
            claims=["claim1"],
            supported_claims=["claim1"],
            unsupported_claims=[],
            citations=[Citation(book_title="TestBook", page_number=1)],
        )
        MockVerifier.return_value.verify = AsyncMock(return_value=verification)

        graph = build_rag_graph(**svc)
    return graph


# ── Tests ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_full_graph_cache_hit():
    """Cache hit should skip all stages and return cached response."""
    cached = QueryResponse(answer="cached answer", confidence=1.0)
    graph = _build_graph_with_mocks(cache_response=cached.model_dump_json())

    result = await graph.query("cached question", conversation_id="c1")

    assert result.answer == "cached answer"


@pytest.mark.asyncio
async def test_full_graph_no_retrieval():
    """When retrieval unavailable, direct_llm path should be taken."""
    graph = _build_graph_with_mocks(retrieval_available=False)

    result = await graph.query("test question", conversation_id="c1")

    assert result is not None
    assert result.confidence == 0.5


@pytest.mark.asyncio
async def test_full_graph_no_chunks():
    """When no chunks retrieved, should get 'no information' response."""
    graph = _build_graph_with_mocks(chunks=[])

    result = await graph.query("obscure question", conversation_id="c1")

    assert "could not find" in result.answer.lower()
    assert result.confidence == 0.0


@pytest.mark.asyncio
async def test_full_graph_happy_path():
    """Full 5-stage pipeline should produce a verified response."""
    graph = _build_graph_with_mocks()

    result = await graph.query(
        "test question",
        conversation_id="c1",
        user_id="s1",
    )

    assert result.answer is not None
    assert result.confidence > 0
    assert len(result.citations) > 0


@pytest.mark.asyncio
async def test_stream_no_retrieval():
    """Streaming with no retrieval should yield tokens then done."""
    graph = _build_graph_with_mocks(retrieval_available=False)

    # Mock the generator's generate_stream on the services
    async def fake_stream(**kwargs):
        for token in ["Hello", " ", "world"]:
            yield token

    graph._services["generator"].generate_stream = fake_stream

    events = []
    async for event in graph.query_stream("test", conversation_id="c1"):
        events.append(event)

    types = [e["type"] for e in events]
    assert "reasoning" in types
    assert "token" in types
    assert "done" in types
