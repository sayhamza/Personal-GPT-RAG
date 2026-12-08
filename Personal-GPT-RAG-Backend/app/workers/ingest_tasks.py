"""
Single-document ingestion Celery task.
"""

from __future__ import annotations

from pathlib import Path

import structlog

from app.workers.celery_app import celery_app, get_worker_embedder
from app.workers.db_helpers import save_chunk_metadata, upsert_ingestion_record

logger = structlog.get_logger(__name__)


@celery_app.task(bind=True, name="ingest_document")
def ingest_document(
    self,
    file_path: str,
    original_filename: str,
    book_title: str = "",
    author: str = "",
    language: str | None = None,
):
    """
    Full ingestion pipeline:
    1. Extract text from PDF/text file
    2. Detect language
    3. Chunk into semantic segments
    4. Generate embeddings
    5. Build sparse vectors (BM25)
    6. Upsert to Qdrant (dense + sparse)
    7. Build Neo4j knowledge graph

    Reports progress back to Celery.
    """
    import asyncio
    import traceback

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        result = loop.run_until_complete(
            _run_ingestion(self, file_path, original_filename, book_title, author, language)
        )
        return result
    except Exception as exc:
        self.update_state(
            state="FAILURE",
            meta={"error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()},
        )
        raise
    finally:
        loop.close()


async def _run_ingestion(task, file_path, original_filename, book_title, author, language):
    """Async ingestion logic."""
    from app.config import get_settings
    from app.ingestion.chunker import chunk_pages
    from app.ingestion.graph_builder import GraphBuilder
    from app.ingestion.processor import extract_file, generate_document_id
    from app.models.schemas import IngestedDocument, IngestionStatus, Language
    from app.services.stores.graph_store import GraphStore
    from app.services.ml.sparse_encoder import BM25SparseEncoder
    from app.services.stores.vector_store import VectorStore

    cfg = get_settings()
    path = Path(file_path)

    # Progress: 10% – extraction
    task.update_state(state="PROGRESS", meta={"progress": 0.1, "total_chunks": 0})

    # Step 1: Extract text
    hint_lang = Language(language) if language else None
    pages = extract_file(path, hint_language=hint_lang)

    if not pages:
        return {"total_chunks": 0, "error": "No text extracted from file"}

    doc_id = generate_document_id(path)

    # Step 2: Chunk
    task.update_state(state="PROGRESS", meta={"progress": 0.3, "total_chunks": 0})

    chunks = chunk_pages(
        pages=pages,
        chunk_size=cfg.chunk_size,
        chunk_overlap=cfg.chunk_overlap,
        document_id=doc_id,
        book_title=book_title,
        author=author,
        source_file=original_filename,
    )

    if not chunks:
        return {"total_chunks": 0, "error": "No chunks generated"}

    # Step 3: Generate embeddings (model pre-loaded at worker startup)
    task.update_state(state="PROGRESS", meta={"progress": 0.5, "total_chunks": len(chunks)})

    embedder = get_worker_embedder()
    embeddings = embedder.embed_chunks(chunks)

    # Step 4: Build sparse vectors
    task.update_state(state="PROGRESS", meta={"progress": 0.65, "total_chunks": len(chunks)})

    sparse_encoder = BM25SparseEncoder()
    sparse_encoder.fit(chunks)
    sparse_vectors = [sparse_encoder.encode(chunk.text) for chunk in chunks]

    # Step 5: Upsert to Qdrant
    task.update_state(state="PROGRESS", meta={"progress": 0.8, "total_chunks": len(chunks)})

    vector_store = VectorStore(cfg)
    await vector_store.initialize()
    point_ids = await vector_store.upsert_chunks(chunks, embeddings, sparse_vectors)

    # Step 5a: Upsert ingestion record in MySQL
    await upsert_ingestion_record(
        filename=original_filename,
        book_title=book_title,
        author=author,
        language=(pages[0].language.value if pages else (hint_lang.value if hint_lang else "")),
        chunk_count=len(chunks),
        file_size_bytes=path.stat().st_size if path.exists() else 0,
        status="completed",
    )

    # Step 5b: Save chunk metadata to MySQL
    await save_chunk_metadata(original_filename, book_title, author, chunks, point_ids)

    # Step 6: Build Neo4j graph
    task.update_state(state="PROGRESS", meta={"progress": 0.9, "total_chunks": len(chunks)})

    graph_store = GraphStore(cfg)
    await graph_store.initialize()

    document = IngestedDocument(
        id=doc_id,
        filename=original_filename,
        book_title=book_title,
        author=author,
        language=pages[0].language if pages else Language.UNKNOWN,
        total_chunks=len(chunks),
        status=IngestionStatus.COMPLETED,
    )

    graph_builder = GraphBuilder(graph_store)
    await graph_builder.build_document_graph(document, chunks)

    await graph_store.close()

    # Step 7: Invalidate cached RAG responses (new documents available)
    try:
        from app.services.stores.session_service import SessionService
        ss = SessionService(cfg)
        await ss.initialize()
        await ss.invalidate_cache()
        await ss.close()
    except Exception:
        pass

    return {"total_chunks": len(chunks), "document_id": doc_id}
