"""
LangGraph RAG pipeline state – flows through all graph nodes.
"""

from __future__ import annotations

from typing import Optional, TypedDict

from app.core.decomposer import DecomposedQuery
from app.core.generator import GenerationResult
from app.core.verifier import VerificationResult
from app.models.schemas import DocumentChunk, QueryResponse


class RAGState(TypedDict, total=False):
    """State object that flows through the LangGraph RAG pipeline."""

    # ── Input ──
    question: str
    conversation_id: Optional[str]
    user_id: Optional[str]

    # ── Stage 1: Decompose output ──
    decomposed: DecomposedQuery

    # ── Stage 2: Retrieve output ──
    retrieved_chunks: list[DocumentChunk]

    # ── Stage 3: Refine output ──
    refined_chunks: list[DocumentChunk]

    # ── Stage 4: Generate output ──
    generation_result: GenerationResult

    # ── Stage 5: Verify output ──
    verification_result: VerificationResult

    # ── Final response ──
    response: QueryResponse

    # ── Control flow flags ──
    cache_hit: bool
    retrieval_available: bool
