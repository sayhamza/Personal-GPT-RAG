"""
LangGraph node functions – thin wrappers around existing stage classes.

Each node is ``async def node_fn(state, config) -> dict`` that:
1. Reads services from ``config["configurable"]``
2. Calls the **unchanged** stage-class method
3. Returns a dict of updated state keys
"""

from __future__ import annotations

import hashlib

from langchain_core.runnables import RunnableConfig

from app.core.decomposer import QueryDecomposer
from app.core.generator import Generator, GenerationResult
from app.core.refiner import Refiner
from app.core.retriever import HybridRetriever
from app.core.state import RAGState
from app.core.verifier import Verifier
from app.models.schemas import (
    ChatMessage,
    Citation,
    MessageRole,
    QueryResponse,
)
from app.services.stores.session_service import SessionService

import structlog

logger = structlog.get_logger(__name__)


# ────────────────────────────────────────────────────────────
# Cache check
# ────────────────────────────────────────────────────────────

async def check_cache_node(state: RAGState, config: RunnableConfig) -> dict:
    """Check Redis cache for a previously-computed response."""
    session_service: SessionService = config["configurable"]["session_service"]
    question = state["question"]

    query_hash = hashlib.md5(question.encode()).hexdigest()  # noqa: S324
    cached = await session_service.get_cached_response(query_hash)

    if cached:
        logger.info("cache_hit", query_hash=query_hash)
        response = QueryResponse.model_validate_json(cached)
        return {"cache_hit": True, "response": response}

    return {"cache_hit": False}


# ────────────────────────────────────────────────────────────
# Stage 1: Decompose
# ────────────────────────────────────────────────────────────

async def decompose_node(state: RAGState, config: RunnableConfig) -> dict:
    """Break complex queries into sub-questions + detect language."""
    decomposer: QueryDecomposer = config["configurable"]["decomposer"]
    decomposed = await decomposer.decompose(state["question"])
    return {"decomposed": decomposed}


# ────────────────────────────────────────────────────────────
# Stage 2: Retrieve
# ────────────────────────────────────────────────────────────

async def retrieve_node(state: RAGState, config: RunnableConfig) -> dict:
    """Hybrid search: dense + sparse + graph traversal."""
    retriever: HybridRetriever = config["configurable"]["retriever"]
    chunks = await retriever.retrieve(state["decomposed"])
    return {"retrieved_chunks": chunks}


# ────────────────────────────────────────────────────────────
# Stage 3: Refine
# ────────────────────────────────────────────────────────────

async def refine_node(state: RAGState, config: RunnableConfig) -> dict:
    """Re-rank, deduplicate, compress chunks."""
    refiner: Refiner = config["configurable"]["refiner"]
    refined = await refiner.refine(
        query=state["decomposed"].english_query,
        chunks=state["retrieved_chunks"],
    )
    return {"refined_chunks": refined}


# ────────────────────────────────────────────────────────────
# Stage 4: Generate
# ────────────────────────────────────────────────────────────

async def generate_node(state: RAGState, config: RunnableConfig) -> dict:
    """Generate answer with chain-of-thought + citations."""
    generator: Generator = config["configurable"]["generator"]
    gen_result = await generator.generate(
        query=state["question"],
        chunks=state.get("refined_chunks", []),
        conversation_id=state.get("conversation_id"),
        user_id=state.get("user_id"),
        language=state["decomposed"].language,
    )
    return {"generation_result": gen_result}


# ────────────────────────────────────────────────────────────
# Stage 5: Verify
# ────────────────────────────────────────────────────────────

async def verify_node(state: RAGState, config: RunnableConfig) -> dict:
    """Self-correction: verify claims against source documents."""
    verifier: Verifier = config["configurable"]["verifier"]
    verification = await verifier.verify(
        state["question"],
        state["generation_result"],
    )
    return {"verification_result": verification}


# ────────────────────────────────────────────────────────────
# Build final response
# ────────────────────────────────────────────────────────────

async def build_response_node(state: RAGState, config: RunnableConfig) -> dict:
    """Assemble QueryResponse from verification result."""
    v = state["verification_result"]
    decomposed = state["decomposed"]

    response = QueryResponse(
        answer=v.verified_answer,
        citations=v.citations,
        confidence=v.confidence,
        conversation_id=state.get("conversation_id", ""),
        reasoning_trace=(
            f"Claims: {len(v.claims)}, "
            f"Supported: {len(v.supported_claims)}, "
            f"Unsupported: {len(v.unsupported_claims)}"
        ),
        sub_questions=decomposed.sub_questions,
    )
    return {"response": response}


# ────────────────────────────────────────────────────────────
# Save + cache
# ────────────────────────────────────────────────────────────

async def save_and_cache_node(state: RAGState, config: RunnableConfig) -> dict:
    """Persist chat history and cache the response in Redis."""
    session_service: SessionService = config["configurable"]["session_service"]
    response: QueryResponse = state["response"]
    user_id = state.get("user_id")
    conversation_id = state.get("conversation_id")

    if user_id and conversation_id:
        try:
            await session_service.append_message(
                user_id,
                conversation_id,
                ChatMessage(role=MessageRole.USER, content=state["question"]),
            )
            await session_service.append_message(
                user_id,
                conversation_id,
                ChatMessage(
                    role=MessageRole.ASSISTANT,
                    content=response.answer,
                    citations=response.citations,
                    confidence=response.confidence,
                ),
            )
        except Exception:
            logger.warning("session_save_failed")

    # Cache
    query_hash = hashlib.md5(state["question"].encode()).hexdigest()  # noqa: S324
    try:
        await session_service.cache_response(query_hash, response.model_dump_json())
    except Exception:
        logger.warning("cache_save_failed")

    return {}


# ────────────────────────────────────────────────────────────
# Fallback: direct LLM (no retrieval)
# ────────────────────────────────────────────────────────────

async def direct_llm_node(state: RAGState, config: RunnableConfig) -> dict:
    """Answer from general LLM knowledge when retrieval is unavailable."""
    generator: Generator = config["configurable"]["generator"]
    gen_result = await generator.generate(
        query=state["question"],
        chunks=[],
        conversation_id=state.get("conversation_id"),
        user_id=state.get("user_id"),
    )
    response = QueryResponse(
        answer=gen_result.answer,
        citations=[],
        confidence=0.5,
        conversation_id=state.get("conversation_id", ""),
    )
    return {"response": response}


# ────────────────────────────────────────────────────────────
# Fallback: no results found
# ────────────────────────────────────────────────────────────

async def no_results_node(state: RAGState, config: RunnableConfig) -> dict:
    """Return a 'no relevant information' response."""
    decomposed = state.get("decomposed")
    sub_questions = decomposed.sub_questions if decomposed else []

    response = QueryResponse(
        answer="I could not find any relevant information in the available sources to answer your question.",
        citations=[],
        confidence=0.0,
        conversation_id=state.get("conversation_id", ""),
        sub_questions=sub_questions,
    )
    return {"response": response}
