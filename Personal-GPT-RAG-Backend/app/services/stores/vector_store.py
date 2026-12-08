"""
Qdrant vector store – dense + sparse (BM25) hybrid search.
"""

from __future__ import annotations

from typing import Sequence

from qdrant_client import AsyncQdrantClient, models
from qdrant_client.models import Distance, PointStruct, SparseVector, VectorParams

from app.config import Settings
from app.models.schemas import ChunkMetadata, DocumentChunk

import structlog

logger = structlog.get_logger(__name__)


class VectorStore:
    """Wraps Qdrant for dense + sparse hybrid search."""

    def __init__(self, config: Settings):
        self._config = config
        self._client: AsyncQdrantClient | None = None
        self._collection = config.qdrant_collection
        self._connected = False

    @property
    def is_connected(self) -> bool:
        return self._connected

    async def initialize(self) -> None:
        self._client = AsyncQdrantClient(
            host=self._config.qdrant_host,
            port=self._config.qdrant_port,
        )
        await self._ensure_collection()
        self._connected = True

    async def _ensure_collection(self) -> None:
        """Create collection if it doesn't exist, and ensure payload indexes."""
        collections = await self._client.get_collections()
        existing = [c.name for c in collections.collections]

        if self._collection not in existing:
            await self._client.create_collection(
                collection_name=self._collection,
                vectors_config={
                    "dense": VectorParams(
                        size=self._config.embedding_dimension,
                        distance=Distance.COSINE,
                    ),
                },
                sparse_vectors_config={
                    "sparse": models.SparseVectorParams(
                        modifier=models.Modifier.IDF,
                    ),
                },
            )
            logger.info("collection_created", name=self._collection)

        # Ensure payload indexes exist (idempotent – safe on existing collections)
        await self._ensure_payload_indexes()

    async def _ensure_payload_indexes(self) -> None:
        """Create payload indexes if they don't already exist."""
        index_fields = {
            "book_title": models.PayloadSchemaType.KEYWORD,
            "language": models.PayloadSchemaType.KEYWORD,
            "source_file": models.PayloadSchemaType.KEYWORD,
            "author": models.PayloadSchemaType.KEYWORD,
        }
        # Get existing indexes
        collection_info = await self._client.get_collection(
            collection_name=self._collection
        )
        existing_indexes = set(collection_info.payload_schema.keys()) if collection_info.payload_schema else set()

        for field_name, field_schema in index_fields.items():
            if field_name not in existing_indexes:
                try:
                    await self._client.create_payload_index(
                        collection_name=self._collection,
                        field_name=field_name,
                        field_schema=field_schema,
                    )
                    logger.info("payload_index_created", field=field_name)
                except Exception as e:
                    # Index might already exist from a race condition – safe to ignore
                    logger.debug("payload_index_skip", field=field_name, reason=str(e))

    async def upsert_chunks(
        self,
        chunks: Sequence[DocumentChunk],
        embeddings: Sequence[list[float]],
        sparse_vectors: Sequence[dict] | None = None,
    ) -> list[int]:
        """Insert or update document chunks with dense + sparse vectors. Returns Qdrant point IDs."""
        points = []
        point_ids = []
        for i, (chunk, emb) in enumerate(zip(chunks, embeddings)):
            vectors = {"dense": emb}

            if sparse_vectors and i < len(sparse_vectors) and sparse_vectors[i]:
                sv = sparse_vectors[i]
                vectors["sparse"] = SparseVector(
                    indices=sv["indices"],
                    values=sv["values"],
                )

            payload = {
                "text": chunk.text,
                "book_title": chunk.metadata.book_title,
                "author": chunk.metadata.author,
                "chapter": chunk.metadata.chapter,
                "page_number": chunk.metadata.page_number,
                "language": chunk.metadata.language.value,
                "source_file": chunk.metadata.source_file,
                "chunk_index": chunk.metadata.chunk_index,
            }

            pid = abs(hash(chunk.id)) % (2**63)
            point_ids.append(pid)
            points.append(PointStruct(
                id=pid,
                vector=vectors,
                payload=payload,
            ))

        # Batch upsert (Qdrant handles batching internally)
        batch_size = 100
        for i in range(0, len(points), batch_size):
            batch = points[i : i + batch_size]
            await self._client.upsert(
                collection_name=self._collection,
                points=batch,
            )

        logger.info("upserted_chunks", count=len(points))
        return point_ids

    async def hybrid_search(
        self,
        dense_vector: list[float],
        sparse_vector: dict | None = None,
        top_k: int = 20,
        book_filter: str | None = None,
        language_filter: str | None = None,
    ) -> list[DocumentChunk]:
        """
        Hybrid search: dense (semantic) + sparse (BM25 keyword).
        Results merged via Reciprocal Rank Fusion (RRF).
        """
        # Build filter conditions
        conditions = []
        if book_filter:
            conditions.append(
                models.FieldCondition(
                    key="book_title",
                    match=models.MatchValue(value=book_filter),
                )
            )
        if language_filter:
            conditions.append(
                models.FieldCondition(
                    key="language",
                    match=models.MatchValue(value=language_filter),
                )
            )

        query_filter = models.Filter(must=conditions) if conditions else None

        # Dense search
        dense_results = await self._client.query_points(
            collection_name=self._collection,
            query=dense_vector,
            using="dense",
            limit=top_k,
            query_filter=query_filter,
            with_payload=True,
        )

        # Sparse search (if sparse vector provided)
        sparse_results = None
        if sparse_vector:
            sparse_qv = SparseVector(
                indices=sparse_vector["indices"],
                values=sparse_vector["values"],
            )
            sparse_results = await self._client.query_points(
                collection_name=self._collection,
                query=sparse_qv,
                using="sparse",
                limit=top_k,
                query_filter=query_filter,
                with_payload=True,
            )

        # Reciprocal Rank Fusion
        return self._rrf_merge(dense_results.points, sparse_results.points if sparse_results else [], top_k)

    def _rrf_merge(
        self,
        dense_points: list,
        sparse_points: list,
        top_k: int,
        k: int = 60,
    ) -> list[DocumentChunk]:
        """Reciprocal Rank Fusion to merge dense + sparse results."""
        scores: dict[int, float] = {}
        point_map: dict[int, object] = {}

        for rank, point in enumerate(dense_points):
            pid = point.id
            scores[pid] = scores.get(pid, 0.0) + 1.0 / (k + rank + 1)
            point_map[pid] = point

        for rank, point in enumerate(sparse_points):
            pid = point.id
            scores[pid] = scores.get(pid, 0.0) + 1.0 / (k + rank + 1)
            point_map[pid] = point

        # Sort by RRF score descending
        sorted_ids = sorted(scores.keys(), key=lambda x: scores[x], reverse=True)[:top_k]

        chunks = []
        for pid in sorted_ids:
            point = point_map[pid]
            payload = point.payload or {}
            chunks.append(DocumentChunk(
                id=str(pid),
                text=payload.get("text", ""),
                metadata=ChunkMetadata(
                    book_title=payload.get("book_title", ""),
                    author=payload.get("author", ""),
                    chapter=payload.get("chapter", ""),
                    page_number=payload.get("page_number"),
                    language=payload.get("language", "unknown"),
                    source_file=payload.get("source_file", ""),
                    chunk_index=payload.get("chunk_index", 0),
                ),
                score=scores[pid],
            ))

        return chunks

    async def get_chunks_by_ids(self, chunk_ids: list[str]) -> list[DocumentChunk]:
        """Retrieve specific chunks by their IDs."""
        if not chunk_ids:
            return []

        int_ids = [abs(hash(cid)) % (2**63) for cid in chunk_ids]
        points = await self._client.retrieve(
            collection_name=self._collection,
            ids=int_ids,
            with_payload=True,
        )

        chunks = []
        for point in points:
            payload = point.payload or {}
            chunks.append(DocumentChunk(
                id=str(point.id),
                text=payload.get("text", ""),
                metadata=ChunkMetadata(
                    book_title=payload.get("book_title", ""),
                    author=payload.get("author", ""),
                    chapter=payload.get("chapter", ""),
                    page_number=payload.get("page_number"),
                    language=payload.get("language", "unknown"),
                    source_file=payload.get("source_file", ""),
                    chunk_index=payload.get("chunk_index", 0),
                ),
            ))
        return chunks

    async def health_check(self) -> bool:
        try:
            # Use REST healthz endpoint directly – more reliable than gRPC
            import httpx
            async with httpx.AsyncClient() as http:
                r = await http.get(
                    f"http://{self._config.qdrant_host}:{self._config.qdrant_port}/healthz",
                    timeout=3.0,
                )
                return r.status_code == 200
        except Exception:
            return False

    async def is_source_file_ingested(self, source_file: str) -> bool:
        """Check if a source file already has chunks in the collection."""
        results = await self._client.scroll(
            collection_name=self._collection,
            scroll_filter=models.Filter(
                must=[
                    models.FieldCondition(
                        key="source_file",
                        match=models.MatchValue(value=source_file),
                    )
                ]
            ),
            limit=1,
            with_payload=False,
            with_vectors=False,
        )
        points, _ = results
        return len(points) > 0

    async def get_all_source_files(self) -> set[str]:
        """Get all unique source_file values from the collection."""
        source_files: set[str] = set()
        offset = None

        while True:
            results = await self._client.scroll(
                collection_name=self._collection,
                scroll_filter=None,
                limit=250,
                offset=offset,
                with_payload=["source_file"],
                with_vectors=False,
            )
            points, next_offset = results

            for point in points:
                sf = point.payload.get("source_file", "")
                if sf:
                    source_files.add(sf)

            if next_offset is None:
                break
            offset = next_offset

        return source_files

    async def delete_by_source_file(self, source_file: str) -> int:
        """Delete all chunks belonging to a source file. Returns count deleted."""
        # First count how many will be deleted
        count = 0
        offset = None
        while True:
            results = await self._client.scroll(
                collection_name=self._collection,
                scroll_filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="source_file",
                            match=models.MatchValue(value=source_file),
                        )
                    ]
                ),
                limit=100,
                offset=offset,
                with_payload=False,
                with_vectors=False,
            )
            points, next_offset = results
            count += len(points)
            if next_offset is None:
                break
            offset = next_offset

        # Delete using filter (efficient with payload index)
        await self._client.delete(
            collection_name=self._collection,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="source_file",
                            match=models.MatchValue(value=source_file),
                        )
                    ]
                )
            ),
        )
        logger.info("deleted_chunks_by_source", source_file=source_file, count=count)
        return count

    async def get_chunks_by_source_file(
        self,
        source_file: str,
        limit: int = 10,
        offset_id: str | None = None,
    ) -> tuple[list[dict], str | None]:
        """Get chunks for a specific source file with pagination."""
        results = await self._client.scroll(
            collection_name=self._collection,
            scroll_filter=models.Filter(
                must=[
                    models.FieldCondition(
                        key="source_file",
                        match=models.MatchValue(value=source_file),
                    )
                ]
            ),
            limit=limit,
            offset=offset_id,
            with_payload=["text", "chunk_index", "page_number", "chapter"],
            with_vectors=False,
        )
        points, next_offset = results

        chunks = []
        for point in points:
            payload = point.payload or {}
            chunks.append({
                "id": str(point.id),
                "text": payload.get("text", ""),
                "chunk_index": payload.get("chunk_index", 0),
                "page_number": payload.get("page_number"),
                "chapter": payload.get("chapter", ""),
            })

        # Sort by chunk_index for display order
        chunks.sort(key=lambda c: c["chunk_index"])
        return chunks, str(next_offset) if next_offset is not None else None

    async def get_documents_paginated(
        self,
        page: int = 1,
        page_size: int = 50,
        language: str | None = None,
        search: str | None = None,
    ) -> dict:
        """
        Get paginated document stats with optional filtering.
        Returns aggregated per-document info without loading entire collection.
        """
        # Build filter
        conditions = []
        if language:
            conditions.append(
                models.FieldCondition(
                    key="language",
                    match=models.MatchValue(value=language),
                )
            )
        if search:
            conditions.append(
                models.FieldCondition(
                    key="source_file",
                    match=models.MatchText(text=search),
                )
            )

        query_filter = models.Filter(must=conditions) if conditions else None

        # Scroll through all matching points to build document aggregation
        documents: dict[str, dict] = {}
        language_counts: dict[str, int] = {}
        offset = None

        while True:
            results = await self._client.scroll(
                collection_name=self._collection,
                scroll_filter=query_filter,
                limit=500,
                offset=offset,
                with_payload=["source_file", "book_title", "language", "author"],
                with_vectors=False,
            )
            points, next_offset = results

            for point in points:
                payload = point.payload or {}
                source = payload.get("source_file", "unknown")
                lang = payload.get("language", "unknown")

                if source not in documents:
                    documents[source] = {
                        "filename": source,
                        "book_title": payload.get("book_title", ""),
                        "author": payload.get("author", ""),
                        "language": lang,
                        "chunks": 0,
                    }
                documents[source]["chunks"] += 1
                language_counts[lang] = language_counts.get(lang, 0) + 1

            if next_offset is None:
                break
            offset = next_offset

        # Sort by chunk count descending
        all_docs = sorted(documents.values(), key=lambda d: d["chunks"], reverse=True)
        total_documents = len(all_docs)

        # Apply pagination
        start = (page - 1) * page_size
        end = start + page_size
        paginated = all_docs[start:end]

        # Language breakdown
        lang_breakdown = [
            {
                "language": lang,
                "chunks": count,
                "documents": sum(1 for d in all_docs if d["language"] == lang),
            }
            for lang, count in sorted(language_counts.items(), key=lambda x: x[1], reverse=True)
        ]

        return {
            "total_documents": total_documents,
            "total_chunks": sum(d["chunks"] for d in all_docs),
            "languages": lang_breakdown,
            "documents": paginated,
            "page": page,
            "page_size": page_size,
            "total_pages": (total_documents + page_size - 1) // page_size,
        }
