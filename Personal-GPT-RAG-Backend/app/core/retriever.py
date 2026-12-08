"""
Stage 2: Hybrid Retrieval
- Dense vector search (semantic similarity)
- Sparse BM25 search (keyword matching)
- Graph traversal (structural relationships)
- Reciprocal Rank Fusion (merge all results)
"""

from __future__ import annotations

from typing import Sequence

from app.config import Settings
from app.core.decomposer import DecomposedQuery
from app.ingestion.embedder import Embedder
from app.ingestion.graph_builder import GraphBuilder
from app.models.schemas import DocumentChunk
from app.services.ml.sparse_encoder import BM25SparseEncoder
from app.services.stores.vector_store import VectorStore

import structlog

logger = structlog.get_logger(__name__)


class HybridRetriever:
    """Performs hybrid retrieval combining dense, sparse, and graph search."""

    def __init__(
        self,
        config: Settings,
        vector_store: VectorStore,
        embedder: Embedder,
        graph_builder: GraphBuilder | None = None,
        sparse_encoder: BM25SparseEncoder | None = None,
    ):
        self._config = config
        self._vector_store = vector_store
        self._embedder = embedder
        self._graph_builder = graph_builder
        self._sparse_encoder = sparse_encoder

    async def retrieve(
        self,
        decomposed: DecomposedQuery,
        top_k: int | None = None,
    ) -> list[DocumentChunk]:
        """
        Retrieve relevant chunks for all sub-questions using hybrid search.
        De-duplicates and aggregates across sub-questions.
        """
        top_k = top_k or self._config.retrieval_top_k
        all_chunks: dict[str, DocumentChunk] = {}

        # Search for each sub-question (or the full English query)
        queries_to_search = decomposed.english_sub_questions or [decomposed.english_query]

        # Also search with original query (for same-language matching)
        if decomposed.original_query != decomposed.english_query:
            queries_to_search.append(decomposed.original_query)

        for query in queries_to_search:
            # Dense embedding
            dense_vector = self._embedder.embed_query(query)

            # Sparse vector
            sparse_vector = None
            if self._sparse_encoder:
                sparse_vector = self._sparse_encoder.encode_query(query)

            # Hybrid search
            chunks = await self._vector_store.hybrid_search(
                dense_vector=dense_vector,
                sparse_vector=sparse_vector,
                top_k=top_k,
            )

            # Aggregate: keep highest score per chunk
            for chunk in chunks:
                existing = all_chunks.get(chunk.id)
                if existing is None or chunk.score > existing.score:
                    all_chunks[chunk.id] = chunk

        # Graph traversal: find structurally related chunks
        if self._graph_builder and all_chunks:
            top_chunk_ids = sorted(all_chunks.keys(), key=lambda k: all_chunks[k].score, reverse=True)[:5]
            related_ids = await self._graph_builder.find_related_chunks(top_chunk_ids, max_hops=2, limit=5)
            same_book_ids = await self._graph_builder.find_same_book_chunks(top_chunk_ids, limit=3)

            # Fetch related chunks from vector store
            extra_ids = list(set(related_ids + same_book_ids))
            if extra_ids:
                extra_chunks = await self._vector_store.get_chunks_by_ids(extra_ids)
                for chunk in extra_chunks:
                    if chunk.id not in all_chunks:
                        chunk.score = 0.01  # Low score, boosted if re-ranker finds it relevant
                        all_chunks[chunk.id] = chunk

        # Sort by score and return top_k
        result = sorted(all_chunks.values(), key=lambda c: c.score, reverse=True)[:top_k]

        logger.info(
            "retrieval_complete",
            unique_chunks=len(result),
            sub_questions=len(queries_to_search),
        )
        return result
