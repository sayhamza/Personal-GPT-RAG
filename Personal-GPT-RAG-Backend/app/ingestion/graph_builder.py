"""
Build knowledge graph relationships in Neo4j from ingested documents.
"""

from __future__ import annotations

from typing import Sequence

from app.models.schemas import DocumentChunk, IngestedDocument

import structlog

logger = structlog.get_logger(__name__)


class GraphBuilder:
    """Creates nodes and relationships in Neo4j for document structure."""

    def __init__(self, graph_store):
        self._graph = graph_store

    async def build_document_graph(
        self,
        document: IngestedDocument,
        chunks: Sequence[DocumentChunk],
    ) -> None:
        """
        Build the full graph for a document:
        (Book)-[:HAS_CHUNK]->(Chunk)
        (Chunk)-[:NEXT]->(Chunk)  sequential ordering
        """
        driver = self._graph.driver

        async with driver.session() as session:
            # Create Book node
            await session.run(
                """
                MERGE (b:Book {id: $doc_id})
                SET b.title = $title,
                    b.author = $author,
                    b.language = $language,
                    b.filename = $filename
                """,
                doc_id=document.id,
                title=document.book_title,
                author=document.author,
                language=document.language.value,
                filename=document.filename,
            )

            # Create Chunk nodes and link to Book
            for chunk in chunks:
                await session.run(
                    """
                    MERGE (c:Chunk {id: $chunk_id})
                    SET c.text = $text,
                        c.page_number = $page,
                        c.chapter = $chapter,
                        c.language = $language,
                        c.chunk_index = $chunk_index
                    WITH c
                    MATCH (b:Book {id: $doc_id})
                    MERGE (b)-[:HAS_CHUNK]->(c)
                    """,
                    chunk_id=chunk.id,
                    text=chunk.text[:500],  # store truncated text in graph
                    page=chunk.metadata.page_number,
                    chapter=chunk.metadata.chapter,
                    language=chunk.metadata.language.value,
                    chunk_index=chunk.metadata.chunk_index,
                    doc_id=document.id,
                )

            # Create sequential NEXT relationships
            for i in range(len(chunks) - 1):
                await session.run(
                    """
                    MATCH (c1:Chunk {id: $id1}), (c2:Chunk {id: $id2})
                    MERGE (c1)-[:NEXT]->(c2)
                    """,
                    id1=chunks[i].id,
                    id2=chunks[i + 1].id,
                )

        logger.info(
            "graph_built",
            doc_id=document.id,
            nodes=len(chunks) + 1,
            relationships=len(chunks),
        )

    async def find_related_chunks(
        self,
        chunk_ids: list[str],
        max_hops: int = 2,
        limit: int = 10,
    ) -> list[str]:
        """
        Traverse graph to find related chunks within max_hops.
        Returns chunk IDs of related/neighboring content.
        """
        if not chunk_ids:
            return []

        driver = self._graph.driver
        related_ids: list[str] = []

        async with driver.session() as session:
            # Neo4j doesn't allow parameters in variable-length patterns,
            # so we interpolate max_hops as a literal into the query string.
            query = f"""
                UNWIND $chunk_ids AS cid
                MATCH (c:Chunk {{id: cid}})-[:NEXT*1..{int(max_hops)}]-(related:Chunk)
                WHERE NOT related.id IN $chunk_ids
                RETURN DISTINCT related.id AS rid
                LIMIT $limit
                """
            result = await session.run(
                query,
                chunk_ids=chunk_ids,
                limit=limit,
            )
            records = await result.data()
            related_ids = [r["rid"] for r in records]

        return related_ids

    async def find_same_book_chunks(
        self,
        chunk_ids: list[str],
        limit: int = 5,
    ) -> list[str]:
        """Find other chunks from the same book(s)."""
        if not chunk_ids:
            return []

        driver = self._graph.driver

        async with driver.session() as session:
            result = await session.run(
                """
                UNWIND $chunk_ids AS cid
                MATCH (c:Chunk {id: cid})<-[:HAS_CHUNK]-(b:Book)-[:HAS_CHUNK]->(other:Chunk)
                WHERE NOT other.id IN $chunk_ids
                RETURN DISTINCT other.id AS oid
                LIMIT $limit
                """,
                chunk_ids=chunk_ids,
                limit=limit,
            )
            records = await result.data()
            return [r["oid"] for r in records]
