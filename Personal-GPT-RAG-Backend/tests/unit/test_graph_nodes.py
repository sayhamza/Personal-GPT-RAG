"""
Unit tests for LangGraph node functions.
Each node is a pure async function → testable with mock services.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.decomposer import DecomposedQuery
from app.core.generator import GenerationResult
from app.core.graph_nodes import (
    build_response_node,
    check_cache_node,
    decompose_node,
    direct_llm_node,
    generate_node,
    no_results_node,
    refine_node,
    retrieve_node,
    save_and_cache_node,
    verify_node,
)
from app.core.verifier import VerificationResult
from app.models.schemas import (
    ChunkMetadata,
    Citation,
    DocumentChunk,
    Language,
    QueryResponse,
)


# ── Helpers ──────────────────────────────────────────────────

def _make_config(**services):
    return {"configurable": services}


def _make_decomposed(query="test question"):
    return DecomposedQuery(
        original_query=query,
        language=Language.ENGLISH,
        sub_questions=["sub1"],
        english_query=query,
        english_sub_questions=["sub1"],
    )


def _make_chunks(n=3):
    return [
        DocumentChunk(
            id=f"chunk_{i}",
            text=f"Some text {i}",
            metadata=ChunkMetadata(book_title="Book A", page_number=i),
            score=1.0 - i * 0.1,
        )
        for i in range(n)
    ]


def _make_gen_result(answer="Generated answer"):
    return GenerationResult(
        answer=answer,
        citations=[Citation(book_title="Book A", page_number=1)],
        source_chunks=_make_chunks(2),
    )


def _make_verification(answer="Verified answer", confidence=0.9):
    return VerificationResult(
        original_answer="Original",
        verified_answer=answer,
        confidence=confidence,
        claims=["claim1", "claim2"],
        supported_claims=["claim1", "claim2"],
        unsupported_claims=[],
        citations=[Citation(book_title="Book A", page_number=1)],
    )


# ── check_cache_node ─────────────────────────────────────

@pytest.mark.asyncio
async def test_check_cache_node_hit():
    cached_response = QueryResponse(answer="cached", confidence=1.0)
    session_svc = AsyncMock()
    session_svc.get_cached_response.return_value = cached_response.model_dump_json()

    result = await check_cache_node(
        {"question": "hello"},
        _make_config(session_service=session_svc),
    )

    assert result["cache_hit"] is True
    assert result["response"].answer == "cached"
    session_svc.get_cached_response.assert_called_once()


@pytest.mark.asyncio
async def test_check_cache_node_miss():
    session_svc = AsyncMock()
    session_svc.get_cached_response.return_value = None

    result = await check_cache_node(
        {"question": "new question"},
        _make_config(session_service=session_svc),
    )

    assert result["cache_hit"] is False
    assert "response" not in result


# ── decompose_node ───────────────────────────────────────

@pytest.mark.asyncio
async def test_decompose_node():
    decomposed = _make_decomposed()
    mock_decomposer = AsyncMock()
    mock_decomposer.decompose.return_value = decomposed

    result = await decompose_node(
        {"question": "test question"},
        _make_config(decomposer=mock_decomposer),
    )

    assert result["decomposed"] is decomposed
    mock_decomposer.decompose.assert_called_once_with("test question")


# ── retrieve_node ────────────────────────────────────────

@pytest.mark.asyncio
async def test_retrieve_node():
    chunks = _make_chunks(5)
    mock_retriever = AsyncMock()
    mock_retriever.retrieve.return_value = chunks
    decomposed = _make_decomposed()

    result = await retrieve_node(
        {"decomposed": decomposed},
        _make_config(retriever=mock_retriever),
    )

    assert result["retrieved_chunks"] == chunks
    mock_retriever.retrieve.assert_called_once_with(decomposed)


@pytest.mark.asyncio
async def test_retrieve_node_empty():
    mock_retriever = AsyncMock()
    mock_retriever.retrieve.return_value = []

    result = await retrieve_node(
        {"decomposed": _make_decomposed()},
        _make_config(retriever=mock_retriever),
    )

    assert result["retrieved_chunks"] == []


# ── refine_node ──────────────────────────────────────────

@pytest.mark.asyncio
async def test_refine_node():
    chunks = _make_chunks(3)
    refined = _make_chunks(2)
    mock_refiner = AsyncMock()
    mock_refiner.refine.return_value = refined
    decomposed = _make_decomposed("english query")

    result = await refine_node(
        {"decomposed": decomposed, "retrieved_chunks": chunks},
        _make_config(refiner=mock_refiner),
    )

    assert result["refined_chunks"] == refined
    mock_refiner.refine.assert_called_once_with(
        query="english query", chunks=chunks,
    )


# ── generate_node ────────────────────────────────────────

@pytest.mark.asyncio
async def test_generate_node():
    gen_result = _make_gen_result()
    mock_generator = AsyncMock()
    mock_generator.generate.return_value = gen_result
    decomposed = _make_decomposed()
    refined = _make_chunks(2)

    result = await generate_node(
        {
            "question": "test",
            "decomposed": decomposed,
            "refined_chunks": refined,
            "conversation_id": "conv1",
            "user_id": "sess1",
        },
        _make_config(generator=mock_generator),
    )

    assert result["generation_result"] is gen_result
    mock_generator.generate.assert_called_once()


# ── verify_node ──────────────────────────────────────────

@pytest.mark.asyncio
async def test_verify_node():
    gen_result = _make_gen_result()
    verification = _make_verification()
    mock_verifier = AsyncMock()
    mock_verifier.verify.return_value = verification

    result = await verify_node(
        {"question": "test", "generation_result": gen_result},
        _make_config(verifier=mock_verifier),
    )

    assert result["verification_result"] is verification
    mock_verifier.verify.assert_called_once_with("test", gen_result)


# ── build_response_node ──────────────────────────────────

@pytest.mark.asyncio
async def test_build_response_node():
    verification = _make_verification("final answer", 0.95)
    decomposed = _make_decomposed()

    result = await build_response_node(
        {
            "verification_result": verification,
            "decomposed": decomposed,
            "conversation_id": "conv1",
        },
        _make_config(),
    )

    response = result["response"]
    assert isinstance(response, QueryResponse)
    assert response.answer == "final answer"
    assert response.confidence == 0.95
    assert response.conversation_id == "conv1"
    assert "Claims: 2" in response.reasoning_trace


# ── save_and_cache_node ──────────────────────────────────

@pytest.mark.asyncio
async def test_save_and_cache_node():
    session_svc = AsyncMock()
    response = QueryResponse(answer="saved", confidence=0.9)

    result = await save_and_cache_node(
        {
            "question": "q",
            "response": response,
            "user_id": "s1",
            "conversation_id": "c1",
        },
        _make_config(session_service=session_svc),
    )

    assert result == {}
    assert session_svc.append_message.call_count == 2
    session_svc.cache_response.assert_called_once()


@pytest.mark.asyncio
async def test_save_and_cache_node_no_session():
    session_svc = AsyncMock()
    response = QueryResponse(answer="saved", confidence=0.9)

    await save_and_cache_node(
        {"question": "q", "response": response},
        _make_config(session_service=session_svc),
    )

    session_svc.append_message.assert_not_called()
    session_svc.cache_response.assert_called_once()


# ── direct_llm_node ──────────────────────────────────────

@pytest.mark.asyncio
async def test_direct_llm_node():
    gen_result = _make_gen_result("direct answer")
    mock_generator = AsyncMock()
    mock_generator.generate.return_value = gen_result

    result = await direct_llm_node(
        {"question": "test", "conversation_id": "c1"},
        _make_config(generator=mock_generator),
    )

    response = result["response"]
    assert response.answer == "direct answer"
    assert response.confidence == 0.5
    assert response.citations == []


# ── no_results_node ──────────────────────────────────────

@pytest.mark.asyncio
async def test_no_results_node():
    decomposed = _make_decomposed()

    result = await no_results_node(
        {"decomposed": decomposed, "conversation_id": "c1"},
        _make_config(),
    )

    response = result["response"]
    assert "could not find" in response.answer.lower()
    assert response.confidence == 0.0
    assert response.sub_questions == ["sub1"]


@pytest.mark.asyncio
async def test_no_results_node_no_decomposed():
    result = await no_results_node(
        {"conversation_id": "c1"},
        _make_config(),
    )

    response = result["response"]
    assert response.confidence == 0.0
    assert response.sub_questions == []
