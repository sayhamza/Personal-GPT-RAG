"""
Cross-encoder re-ranker for filtering noise from retrieval results.
"""

from __future__ import annotations

from typing import Sequence

from sentence_transformers import CrossEncoder

from app.config import Settings
from app.models.schemas import DocumentChunk

import structlog

logger = structlog.get_logger(__name__)


class ReRanker:
    """Re-rank retrieved chunks using a cross-encoder model."""

    def __init__(self, config: Settings):
        self._config = config
        self._model: CrossEncoder | None = None

    def _load_model(self) -> CrossEncoder:
        if self._model is None:
            logger.info("loading_reranker", model=self._config.reranker_model_name)
            self._model = CrossEncoder(self._config.reranker_model_name)
        return self._model

    def rerank(
        self,
        query: str,
        chunks: Sequence[DocumentChunk],
        top_k: int | None = None,
    ) -> list[DocumentChunk]:
        """
        Re-rank chunks by relevance to the query.
        Returns top_k most relevant chunks sorted by score.
        """
        if not chunks:
            return []

        top_k = top_k or self._config.rerank_top_k
        model = self._load_model()

        # Create query-document pairs
        pairs = [(query, chunk.text) for chunk in chunks]

        # Score all pairs
        scores = model.predict(pairs)

        # Attach scores and sort
        scored_chunks = []
        for chunk, score in zip(chunks, scores):
            reranked = DocumentChunk(
                id=chunk.id,
                text=chunk.text,
                metadata=chunk.metadata,
                score=float(score),
            )
            scored_chunks.append(reranked)

        scored_chunks.sort(key=lambda c: c.score, reverse=True)

        result = scored_chunks[:top_k]
        logger.info(
            "reranked",
            input_count=len(chunks),
            output_count=len(result),
            top_score=result[0].score if result else 0,
        )
        return result
