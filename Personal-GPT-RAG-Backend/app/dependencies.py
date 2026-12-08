"""
FastAPI dependency injection – thread-safe async singletons via asyncio.Lock.

Usage in route handlers:
    vector_store = await get_vector_store()
    rag_graph = await get_rag_graph()
"""

from __future__ import annotations

import asyncio

import structlog

from app.config import Settings, get_settings

logger = structlog.get_logger(__name__)

# ── Locks for thread-safe lazy init ──
_locks: dict[str, asyncio.Lock] = {}


def _get_lock(name: str) -> asyncio.Lock:
    """Get or create a named lock (safe at module level)."""
    if name not in _locks:
        _locks[name] = asyncio.Lock()
    return _locks[name]


# ── Settings ──


def get_config() -> Settings:
    return get_settings()


# ── Vector Store ──

_vector_store = None


async def get_vector_store():
    global _vector_store
    async with _get_lock("vector_store"):
        if _vector_store is None:
            from app.services.stores.vector_store import VectorStore

            cfg = get_settings()
            _vector_store = VectorStore(cfg)
            try:
                await _vector_store.initialize()
                logger.info("vector_store_initialized")
            except Exception as e:
                logger.warning("vector_store_init_failed", error=str(e))
    return _vector_store


# ── Graph Store ──

_graph_store = None


async def get_graph_store():
    global _graph_store
    async with _get_lock("graph_store"):
        if _graph_store is None:
            from app.services.stores.graph_store import GraphStore

            cfg = get_settings()
            _graph_store = GraphStore(cfg)
            try:
                await _graph_store.initialize()
                logger.info("graph_store_initialized")
            except Exception as e:
                logger.warning("graph_store_init_failed", error=str(e))
    return _graph_store


# ── LLM Service ──

_llm_service = None


def get_llm_service():
    global _llm_service
    if _llm_service is None:
        from app.services.ml.llm_service import LLMService

        cfg = get_settings()
        _llm_service = LLMService(cfg)
    return _llm_service


# ── Embedder ──

_embedder = None


def get_embedder():
    global _embedder
    if _embedder is None:
        from app.ingestion.embedder import Embedder

        cfg = get_settings()
        _embedder = Embedder(cfg)
    return _embedder


# ── Re-ranker ──

_reranker = None


def get_reranker():
    global _reranker
    if _reranker is None:
        from app.services.ml.reranker import ReRanker

        cfg = get_settings()
        _reranker = ReRanker(cfg)
    return _reranker


# ── Session / Cache (Redis) ──

_session_service = None


async def get_session_service():
    global _session_service
    async with _get_lock("session_service"):
        if _session_service is None:
            from app.services.stores.session_service import SessionService

            cfg = get_settings()
            _session_service = SessionService(cfg)
            try:
                await _session_service.initialize()
                logger.info("session_service_initialized")
            except Exception as e:
                logger.warning("session_service_init_failed", error=str(e))
    return _session_service


# ── LangGraph Pipeline ──

_rag_graph = None


async def get_rag_graph():
    global _rag_graph
    async with _get_lock("rag_graph"):
        if _rag_graph is None:
            from app.core.rag_graph import build_rag_graph

            _rag_graph = build_rag_graph(
                config=get_settings(),
                vector_store=await get_vector_store(),
                graph_store=await get_graph_store(),
                llm_service=get_llm_service(),
                embedder=get_embedder(),
                reranker=get_reranker(),
                session_service=await get_session_service(),
            )
            logger.info("rag_graph_built")
    return _rag_graph


# ── Cleanup (called from lifespan shutdown) ──


async def shutdown_services():
    """Gracefully close all service connections."""
    global _graph_store, _session_service, _vector_store, _rag_graph, _llm_service, _embedder, _reranker

    if _graph_store:
        try:
            await _graph_store.close()
        except Exception:
            pass
    if _session_service:
        try:
            await _session_service.close()
        except Exception:
            pass

    _vector_store = None
    _graph_store = None
    _session_service = None
    _rag_graph = None
    _llm_service = None
    _embedder = None
    _reranker = None
