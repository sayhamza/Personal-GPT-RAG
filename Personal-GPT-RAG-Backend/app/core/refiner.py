"""
Stage 3: Refinement
- Cross-encoder re-ranking (filter noise)
- Context compression (summarize long passages)
- Deduplication + relevance threshold
"""

from __future__ import annotations

from typing import Sequence

from app.config import Settings
from app.models.schemas import DocumentChunk
from app.services.ml.llm_service import LLMService
from app.services.ml.reranker import ReRanker

import structlog

logger = structlog.get_logger(__name__)


class Refiner:
    """Re-ranks and compresses retrieved chunks for optimal generation context."""

    def __init__(
        self,
        config: Settings,
        reranker: ReRanker,
        llm_service: LLMService,
    ):
        self._config = config
        self._reranker = reranker
        self._llm = llm_service

    async def refine(
        self,
        query: str,
        chunks: Sequence[DocumentChunk],
        top_k: int | None = None,
    ) -> list[DocumentChunk]:
        """
        1. Re-rank all chunks by cross-encoder relevance
        2. Apply relevance threshold
        3. Compress overly long chunks
        4. Remove near-duplicates
        """
        if not chunks:
            return []

        top_k = top_k or self._config.rerank_top_k

        # Step 1: Cross-encoder re-ranking
        reranked = self._reranker.rerank(query, chunks, top_k=min(top_k * 2, len(chunks)))

        # Step 2: Apply relevance threshold
        threshold = 0.01  # cross-encoder scores can be negative; keep reasonable results
        filtered = [c for c in reranked if c.score > threshold]

        if not filtered:
            # If all below threshold, keep top 2 anyway
            filtered = reranked[:2]

        # Step 3: Remove near-duplicates (>80% text overlap)
        deduplicated = self._deduplicate(filtered)

        # Step 4: Compress long chunks
        compressed = []
        for chunk in deduplicated[:top_k]:
            if len(chunk.text) > 1500:  # Long chunk – compress
                compressed_text = await self._llm.compress_context(chunk.text, query)
                if compressed_text and compressed_text != "NOT_RELEVANT":
                    chunk_copy = DocumentChunk(
                        id=chunk.id,
                        text=compressed_text,
                        metadata=chunk.metadata,
                        score=chunk.score,
                    )
                    compressed.append(chunk_copy)
                # Skip if NOT_RELEVANT
            else:
                compressed.append(chunk)

        logger.info(
            "refinement_complete",
            input=len(chunks),
            after_rerank=len(reranked),
            after_filter=len(filtered),
            after_dedup=len(deduplicated),
            final=len(compressed),
        )
        return compressed

    def _deduplicate(self, chunks: Sequence[DocumentChunk]) -> list[DocumentChunk]:
        """Remove near-duplicate chunks based on text overlap."""
        if not chunks:
            return []

        result = [chunks[0]]

        for chunk in chunks[1:]:
            is_dup = False
            for existing in result:
                overlap = self._text_overlap(chunk.text, existing.text)
                if overlap > 0.8:
                    is_dup = True
                    break
            if not is_dup:
                result.append(chunk)

        return result

    @staticmethod
    def _text_overlap(text1: str, text2: str) -> float:
        """Calculate word-level Jaccard similarity."""
        words1 = set(text1.lower().split())
        words2 = set(text2.lower().split())
        if not words1 or not words2:
            return 0.0
        intersection = words1 & words2
        union = words1 | words2
        return len(intersection) / len(union)
