"""
Embedding generation using sentence-transformers (multilingual-e5-large).
"""

from __future__ import annotations

from typing import Sequence

import numpy as np
from sentence_transformers import SentenceTransformer

from app.config import Settings
from app.models.schemas import DocumentChunk, Language

import structlog

logger = structlog.get_logger(__name__)

# Prefix required by E5 models for best results
_QUERY_PREFIX = "query: "
_PASSAGE_PREFIX = "passage: "


class Embedder:
    """Generates dense embeddings for document chunks and queries."""

    def __init__(self, config: Settings):
        self._config = config
        self._model: SentenceTransformer | None = None

    def _load_model(self) -> SentenceTransformer:
        if self._model is None:
            logger.info("loading_embedding_model", model=self._config.embedding_model_name)
            self._model = SentenceTransformer(
                self._config.embedding_model_name,
                trust_remote_code=True,
            )
        return self._model

    def embed_query(self, query: str) -> list[float]:
        """Embed a single query string."""
        model = self._load_model()
        text = f"{_QUERY_PREFIX}{query}"
        embedding = model.encode(text, normalize_embeddings=True)
        return embedding.tolist()

    def embed_chunks(self, chunks: Sequence[DocumentChunk], batch_size: int = 32) -> list[list[float]]:
        """Embed a batch of document chunks."""
        model = self._load_model()
        texts = [f"{_PASSAGE_PREFIX}{chunk.text}" for chunk in chunks]

        all_embeddings: list[list[float]] = []
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            embeddings = model.encode(batch, normalize_embeddings=True, show_progress_bar=False)
            all_embeddings.extend(embeddings.tolist())
            logger.info("embedded_batch", batch_start=i, batch_size=len(batch))

        return all_embeddings

    @property
    def dimension(self) -> int:
        return self._config.embedding_dimension
