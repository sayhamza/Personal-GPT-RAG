"""
LangGraph RAG pipeline.

Builds a ``StateGraph[RAGState]`` with conditional edges for the
5-stage pipeline: Decompose → Retrieve → Refine → Generate → Verify.
"""

from __future__ import annotations

from typing import Any, AsyncGenerator

from langgraph.graph import END, StateGraph

from app.config import Settings
from app.core.decomposer import QueryDecomposer
from app.core.generator import Generator, GenerationResult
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
from app.core.refiner import Refiner
from app.core.retriever import HybridRetriever
from app.core.state import RAGState
from app.core.verifier import Verifier
from app.ingestion.embedder import Embedder
from app.ingestion.graph_builder import GraphBuilder
from app.models.schemas import (
    ChatMessage,
    MessageRole,
    QueryResponse,
)
from app.services.ml.llm_service import LLMService
from app.services.ml.reranker import ReRanker
from app.services.stores.session_service import SessionService
from app.services.stores.vector_store import VectorStore

import structlog

logger = structlog.get_logger(__name__)


# ────────────────────────────────────────────────────────────
# Conditional edge routers
# ────────────────────────────────────────────────────────────

def route_after_cache(state: RAGState) -> str:
    """After cache check: hit → END, miss → check retrieval availability."""
    if state.get("cache_hit"):
        return END
    if state.get("retrieval_available"):
        return "decompose"
    return "direct_llm"


def route_after_retrieve(state: RAGState) -> str:
    """After retrieval: chunks found → refine, none → no_results."""
    if state.get("retrieved_chunks"):
        return "refine"
    return "no_results"


# ────────────────────────────────────────────────────────────
# Compiled graph wrapper
# ────────────────────────────────────────────────────────────

class RAGGraph:
    """
    Compiled LangGraph pipeline with service context.

    Provides ``query()`` and ``query_stream()`` methods that the API
    layer calls for both REST and WebSocket endpoints.
    """

    def __init__(self, compiled_graph, services: dict[str, Any]):
        self._graph = compiled_graph
        self._services = services

    # ── Non-streaming ──────────────────────────────────────

    async def query(
        self,
        question: str,
        conversation_id: str | None = None,
        user_id: str | None = None,
    ) -> QueryResponse:
        """Execute the full graph (non-streaming)."""
        logger.info("graph_start", question=question[:100])

        result = await self._graph.ainvoke(
            {
                "question": question,
                "conversation_id": conversation_id,
                "user_id": user_id,
                "retrieval_available": self._services["retrieval_available"],
            },
            config={"configurable": self._services},
        )

        response: QueryResponse = result["response"]
        response.conversation_id = conversation_id or response.conversation_id
        logger.info("graph_complete", confidence=response.confidence)
        return response

    # ── Streaming ──────────────────────────────────────────

    async def query_stream(
        self,
        question: str,
        conversation_id: str | None = None,
        user_id: str | None = None,
    ) -> AsyncGenerator[dict, None]:
        """
        Execute the RAG pipeline with streaming generation.
        Yields dicts matching the original pipeline format:
        ``{"type": "token|citations|reasoning|done|correction", ...}``

        Strategy: run stages 1-3 via the graph, stream stage 4 directly,
        then run stage 5 via the existing verifier.
        """
        logger.info("graph_stream_start", question=question[:100])
        services = self._services
        retrieval_available: bool = services["retrieval_available"]
        generator: Generator = services["generator"]
        session_service: SessionService = services["session_service"]

        # ── Fast path: no retrieval ──
        if not retrieval_available:
            yield {
                "type": "reasoning",
                "content": "Knowledge base not connected. Answering from general knowledge...",
            }
            full_answer = ""
            async for token in generator.generate_stream(
                query=question,
                chunks=[],
                conversation_id=conversation_id,
                user_id=user_id,
            ):
                full_answer += token
                yield {"type": "token", "content": token}

            if user_id and conversation_id:
                try:
                    await session_service.append_message(
                        user_id, conversation_id,
                        ChatMessage(role=MessageRole.USER, content=question),
                    )
                    await session_service.append_message(
                        user_id, conversation_id,
                        ChatMessage(role=MessageRole.ASSISTANT, content=full_answer),
                    )
                except Exception:
                    logger.warning("session_save_failed")

            yield {"type": "done", "confidence": 0.5, "citations": [], "conversation_id": conversation_id or ""}
            return

        # ── Full RAG: stages 1-3 via graph partial run ──
        decomposer: QueryDecomposer = services["decomposer"]
        retriever: HybridRetriever = services["retriever"]
        refiner: Refiner = services["refiner"]
        verifier: Verifier = services["verifier"]
        config = services["config"]

        # Stage 1: Decompose
        try:
            decomposed = await decomposer.decompose(question)
        except Exception as e:
            logger.error("decompose_failed", error=str(e))
            yield {"type": "reasoning", "content": "Query analysis failed, using original query..."}
            # Fallback: treat as simple query
            from app.core.decomposer import DecomposedQuery
            from app.models.schemas import Language
            decomposed = DecomposedQuery(
                original_query=question,
                english_query=question,
                sub_questions=[question],
                english_sub_questions=[question],
                language=Language.ENGLISH,
            )

        yield {
            "type": "reasoning",
            "content": (
                f"Analyzing query... Detected language: {decomposed.language.value}. "
                f"Sub-questions: {len(decomposed.sub_questions)}"
            ),
        }

        # Stage 2: Retrieve
        try:
            chunks = await retriever.retrieve(decomposed)
        except Exception as e:
            logger.error("retrieve_failed", error=str(e))
            yield {
                "type": "token",
                "content": "I encountered an error searching the knowledge base. Please try again.",
            }
            yield {"type": "done", "confidence": 0.0, "citations": []}
            return

        if not chunks:
            yield {
                "type": "token",
                "content": "I could not find any relevant information in the available sources to answer your question.",
            }
            yield {"type": "done", "confidence": 0.0, "citations": []}
            return

        yield {
            "type": "reasoning",
            "content": f"Retrieved {len(chunks)} relevant passages. Re-ranking...",
        }

        # Stage 3: Refine
        try:
            refined_chunks = await refiner.refine(
                query=decomposed.english_query,
                chunks=chunks,
            )
        except Exception as e:
            logger.error("refine_failed", error=str(e))
            refined_chunks = chunks[:5]  # fallback: use top 5 raw chunks
        yield {
            "type": "reasoning",
            "content": f"Refined to {len(refined_chunks)} most relevant passages. Generating answer...",
        }

        # Stage 4: Generate (streaming, token-by-token)
        full_answer = ""
        async for token in generator.generate_stream(
            query=question,
            chunks=refined_chunks,
            conversation_id=conversation_id,
            user_id=user_id,
            language=decomposed.language,
        ):
            full_answer += token
            yield {"type": "token", "content": token}

        # Stage 5: Verify
        gen_result = GenerationResult(
            answer=full_answer,
            citations=generator._extract_citations(full_answer, refined_chunks),
            source_chunks=list(refined_chunks),
        )
        verification = await verifier.verify(question, gen_result)

        if (
            verification.confidence < config.confidence_threshold
            and verification.verified_answer != full_answer
        ):
            yield {"type": "correction", "content": verification.verified_answer}

        yield {
            "type": "citations",
            "citations": [c.model_dump() for c in verification.citations],
        }
        yield {
            "type": "done",
            "confidence": verification.confidence,
            "conversation_id": conversation_id or "",
        }

        # Save to history
        if user_id and conversation_id:
            await session_service.append_message(
                user_id, conversation_id,
                ChatMessage(role=MessageRole.USER, content=question),
            )
            await session_service.append_message(
                user_id, conversation_id,
                ChatMessage(
                    role=MessageRole.ASSISTANT,
                    content=verification.verified_answer,
                    citations=verification.citations,
                    confidence=verification.confidence,
                ),
            )


# ────────────────────────────────────────────────────────────
# Graph builder
# ────────────────────────────────────────────────────────────

def build_rag_graph(
    config: Settings,
    vector_store: VectorStore,
    graph_store,
    llm_service: LLMService,
    embedder: Embedder,
    reranker: ReRanker,
    session_service: SessionService,
) -> RAGGraph:
    """Build and compile the LangGraph RAG pipeline."""

    graph = StateGraph(RAGState)

    # ── Nodes ──
    graph.add_node("check_cache", check_cache_node)
    graph.add_node("decompose", decompose_node)
    graph.add_node("retrieve", retrieve_node)
    graph.add_node("refine", refine_node)
    graph.add_node("generate", generate_node)
    graph.add_node("verify", verify_node)
    graph.add_node("build_response", build_response_node)
    graph.add_node("save_and_cache", save_and_cache_node)
    graph.add_node("direct_llm", direct_llm_node)
    graph.add_node("no_results", no_results_node)

    # ── Entry point ──
    graph.set_entry_point("check_cache")

    # ── Conditional edges ──
    graph.add_conditional_edges("check_cache", route_after_cache)
    graph.add_conditional_edges("retrieve", route_after_retrieve)

    # ── Linear edges ──
    graph.add_edge("decompose", "retrieve")
    graph.add_edge("refine", "generate")
    graph.add_edge("generate", "verify")
    graph.add_edge("verify", "build_response")
    graph.add_edge("build_response", "save_and_cache")
    graph.add_edge("save_and_cache", END)
    graph.add_edge("direct_llm", "save_and_cache")
    graph.add_edge("no_results", "save_and_cache")

    # ── Compile ──
    compiled = graph.compile()

    # ── Determine retrieval availability ──
    retrieval_available = vector_store.is_connected

    # ── Build stage instances (reusing existing classes unchanged) ──
    graph_builder = GraphBuilder(graph_store) if graph_store else None

    retriever = (
        HybridRetriever(
            config=config,
            vector_store=vector_store,
            embedder=embedder,
            graph_builder=graph_builder,
        )
        if retrieval_available
        else None
    )
    refiner = (
        Refiner(config=config, reranker=reranker, llm_service=llm_service)
        if retrieval_available
        else None
    )
    verifier = (
        Verifier(config=config, llm_service=llm_service)
        if retrieval_available
        else None
    )

    services = {
        "config": config,
        "vector_store": vector_store,
        "graph_store": graph_store,
        "llm_service": llm_service,
        "embedder": embedder,
        "reranker": reranker,
        "session_service": session_service,
        "decomposer": QueryDecomposer(llm_service),
        "retriever": retriever,
        "refiner": refiner,
        "generator": Generator(config, llm_service, session_service),
        "verifier": verifier,
        "retrieval_available": retrieval_available,
    }

    logger.info(
        "rag_graph_built",
        retrieval_available=retrieval_available,
        nodes=list(compiled.nodes.keys()),
    )

    return RAGGraph(compiled, services)
