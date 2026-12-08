"""
Document re-ingestion Celery task (delete + re-ingest from Drive).
"""

from __future__ import annotations

from pathlib import Path

import structlog

from app.workers.celery_app import celery_app, get_worker_embedder
from app.workers.db_helpers import (
    remove_ingestion_record,
    save_chunk_metadata,
    upsert_ingestion_record,
)

logger = structlog.get_logger(__name__)


# ━━━ Delete & Re-Ingest Document ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


@celery_app.task(bind=True, name="reingest_document")
def reingest_document(self, source_file: str):
    """
    Delete all chunks for a document from Qdrant + Neo4j, remove from registry,
    then re-ingest from Google Drive if available.
    """
    import asyncio
    import traceback

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        result = loop.run_until_complete(_run_reingest(self, source_file))
        return result
    except Exception as exc:
        self.update_state(
            state="FAILURE",
            meta={"error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()},
        )
        raise
    finally:
        loop.close()


async def _run_reingest(task, source_file: str):
    """Delete document from all stores, then optionally re-ingest from Drive."""
    import os
    import traceback

    from app.config import get_settings
    from app.ingestion.chunker import chunk_pages
    from app.ingestion.graph_builder import GraphBuilder
    from app.ingestion.processor import extract_file, generate_document_id
    from app.models.schemas import IngestedDocument, IngestionStatus, Language
    from app.services.external.gdrive_service import GoogleDriveService
    from app.services.stores.graph_store import GraphStore
    from app.services.ingestion_registry import IngestionRegistry
    from app.services.ml.sparse_encoder import BM25SparseEncoder
    from app.services.stores.vector_store import VectorStore

    cfg = get_settings()

    task.update_state(state="PROGRESS", meta={
        "progress": 0.1, "step": "deleting_from_qdrant", "source_file": source_file,
    })

    # Step 1: Delete from Qdrant
    vector_store = VectorStore(cfg)
    await vector_store.initialize()
    deleted_count = await vector_store.delete_by_source_file(source_file)

    task.update_state(state="PROGRESS", meta={
        "progress": 0.3, "step": "deleting_from_graph", "source_file": source_file,
        "deleted_chunks": deleted_count,
    })

    # Step 2: Delete from Neo4j
    graph_store = GraphStore(cfg)
    await graph_store.initialize()
    await _delete_document_from_graph(graph_store, source_file)

    task.update_state(state="PROGRESS", meta={
        "progress": 0.4, "step": "cleaning_registry", "source_file": source_file,
        "deleted_chunks": deleted_count,
    })

    # Step 3: Remove from registry
    registry = IngestionRegistry(cfg)
    # Find and remove by filename
    records = await registry.get_all_ingested()
    for record in records:
        if record.get("filename") == source_file:
            await registry.remove_record(record["file_id"])
            break

    await remove_ingestion_record(source_file)

    task.update_state(state="PROGRESS", meta={
        "progress": 0.5, "step": "re_ingesting", "source_file": source_file,
        "deleted_chunks": deleted_count,
    })

    # Step 4: Re-ingest from Google Drive if configured
    new_chunks = 0
    if cfg.gdrive_credentials_path and cfg.gdrive_folder_id:
        try:
            gdrive = GoogleDriveService(cfg.gdrive_credentials_path, cfg.gdrive_folder_id)
            gdrive.connect()
            all_files = gdrive.list_all_files()

            # Find the matching file
            target = None
            for f in all_files:
                if f.name == source_file:
                    target = f
                    break

            if target:
                from app.services.external.gdrive_service import DriveFile

                local_path = gdrive.download_to_temp(target)

                task.update_state(state="PROGRESS", meta={
                    "progress": 0.6, "step": "extracting", "source_file": source_file,
                })

                hint_lang = None
                try:
                    hint_lang = Language(target.language)
                except ValueError:
                    pass

                pages = extract_file(local_path, hint_language=hint_lang)
                if pages:
                    doc_id = generate_document_id(local_path)
                    book_title = source_file.rsplit(".", 1)[0].replace("_", " ").replace("-", " ")

                    task.update_state(state="PROGRESS", meta={
                        "progress": 0.7, "step": "chunking", "source_file": source_file,
                    })

                    chunks = chunk_pages(
                        pages=pages,
                        chunk_size=cfg.chunk_size,
                        chunk_overlap=cfg.chunk_overlap,
                        document_id=doc_id,
                        book_title=book_title,
                        author="",
                        source_file=source_file,
                    )

                    if chunks:
                        task.update_state(state="PROGRESS", meta={
                            "progress": 0.8, "step": "embedding", "source_file": source_file,
                        })

                        embedder = get_worker_embedder()
                        embeddings = embedder.embed_chunks(chunks)

                        sparse_encoder = BM25SparseEncoder()
                        sparse_encoder.fit(chunks)
                        sparse_vectors = [sparse_encoder.encode(chunk.text) for chunk in chunks]

                        task.update_state(state="PROGRESS", meta={
                            "progress": 0.9, "step": "storing", "source_file": source_file,
                        })

                        point_ids = await vector_store.upsert_chunks(chunks, embeddings, sparse_vectors)

                        document = IngestedDocument(
                            id=doc_id,
                            filename=source_file,
                            book_title=book_title,
                            author="",
                            language=pages[0].language if pages else Language.UNKNOWN,
                            total_chunks=len(chunks),
                            status=IngestionStatus.COMPLETED,
                        )
                        graph_builder = GraphBuilder(graph_store)
                        await graph_builder.build_document_graph(document, chunks)

                        await registry.mark_ingested(
                            file_id=target.file_id,
                            filename=source_file,
                            language=target.language,
                            total_chunks=len(chunks),
                            document_id=doc_id,
                        )

                        await upsert_ingestion_record(
                            filename=source_file,
                            gdrive_file_id=target.file_id,
                            book_title=book_title,
                            author="",
                            language=(pages[0].language.value if pages else target.language),
                            chunk_count=len(chunks),
                            file_size_bytes=os.path.getsize(local_path) if os.path.exists(local_path) else 0,
                            status="completed",
                        )
                        await save_chunk_metadata(source_file, book_title, "", chunks, point_ids)
                        new_chunks = len(chunks)

                os.unlink(local_path)
        except Exception as e:
            structlog.get_logger().error("reingest_drive_error", error=str(e))

    await graph_store.close()
    await registry.close()

    return {
        "source_file": source_file,
        "deleted_chunks": deleted_count,
        "new_chunks": new_chunks,
        "status": "reingested" if new_chunks > 0 else "deleted_only",
    }


async def _delete_document_from_graph(graph_store, source_file: str):
    """Remove all Neo4j nodes/relationships for a document by filename."""
    try:
        async with graph_store.driver.session() as session:
            # Find book by filename and delete its chunks
            book_title = source_file.rsplit(".", 1)[0].replace("_", " ").replace("-", " ")
            await session.run(
                """
                MATCH (b:Book)
                WHERE b.filename = $filename OR b.title = $title
                OPTIONAL MATCH (b)-[:HAS_CHUNK]->(c:Chunk)
                DETACH DELETE c, b
                """,
                filename=source_file,
                title=book_title,
            )
    except Exception as e:
        structlog.get_logger().warning("graph_delete_failed", error=str(e))
