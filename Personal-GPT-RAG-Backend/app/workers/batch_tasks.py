"""
Batch Google Drive ingestion and auto-sync Celery tasks.
"""

from __future__ import annotations

from pathlib import Path

import structlog

from app.workers.celery_app import celery_app, get_worker_embedder
from app.workers.db_helpers import save_chunk_metadata, upsert_ingestion_record

logger = structlog.get_logger(__name__)


# ━━━ Batch Google Drive Ingestion ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


@celery_app.task(bind=True, name="batch_ingest_gdrive")
def batch_ingest_gdrive(self, file_list: list[dict]):
    """
    Batch ingestion from Google Drive.
    Downloads each file, processes it, and marks it in the registry.
    Skips files that fail without stopping the batch.
    """
    import asyncio
    import traceback

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        result = loop.run_until_complete(_run_batch_gdrive(self, file_list))
        return result
    except Exception as exc:
        self.update_state(
            state="FAILURE",
            meta={"error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()},
        )
        raise
    finally:
        loop.close()


async def _run_batch_gdrive(task, file_list: list[dict]):
    """Process all files from Google Drive sequentially."""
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
    total = len(file_list)
    processed = 0
    failed = 0
    skipped = 0
    results = []

    # Initialize services
    gdrive = GoogleDriveService(cfg.gdrive_credentials_path, cfg.gdrive_folder_id)
    gdrive.connect()

    registry = IngestionRegistry(cfg)
    vector_store = VectorStore(cfg)
    await vector_store.initialize()

    graph_store = GraphStore(cfg)
    await graph_store.initialize()

    embedder = get_worker_embedder()

    for idx, file_info in enumerate(file_list):
        file_id = file_info["file_id"]
        filename = file_info["name"]
        language_code = file_info["language"]

        # Base progress for this file's slot
        file_base = (idx / total) * 0.95

        # Update progress: starting file download
        task.update_state(
            state="PROGRESS",
            meta={
                "progress": file_base,
                "current_file": filename,
                "step": "downloading",
                "processed": processed,
                "failed": failed,
                "skipped": skipped,
                "total": total,
            },
        )

        # Deduplicate only when the file actually exists in Qdrant.
        if await vector_store.is_source_file_ingested(filename):
            # Backfill registry so future syncs are fast
            await registry.mark_ingested(
                file_id=file_id,
                filename=filename,
                language=language_code,
                total_chunks=0,
                document_id="backfilled",
            )
            skipped += 1
            continue

        # If only registry says ingested but Qdrant is missing, re-process the file.
        if await registry.is_ingested(file_id):
            logger.warning(
                "stale_registry_entry_reprocessed",
                file_id=file_id,
                filename=filename,
            )

        try:
            # Download from Drive
            from app.services.external.gdrive_service import DriveFile

            drive_file = DriveFile(
                file_id=file_id,
                name=filename,
                mime_type="",
                language=language_code,
                format_folder=file_info.get("format_folder", ""),
            )
            local_path = gdrive.download_to_temp(drive_file)

            # Per-file sub-progress (each file gets 0.95/total of the bar)
            file_slice = 0.95 / total

            # Step: extracting
            task.update_state(state="PROGRESS", meta={
                "progress": file_base + file_slice * 0.2,
                "current_file": filename, "step": "extracting",
                "processed": processed, "failed": failed, "skipped": skipped, "total": total,
            })

            # Determine language hint
            hint_lang = None
            try:
                hint_lang = Language(language_code)
            except ValueError:
                pass

            # Extract text
            pages = extract_file(local_path, hint_language=hint_lang)
            if not pages:
                failed += 1
                results.append({"file": filename, "status": "empty", "chunks": 0})
                os.unlink(local_path)
                continue

            doc_id = generate_document_id(local_path)

            # Step: chunking
            task.update_state(state="PROGRESS", meta={
                "progress": file_base + file_slice * 0.4,
                "current_file": filename, "step": "chunking",
                "processed": processed, "failed": failed, "skipped": skipped, "total": total,
            })

            # Chunk
            book_title = Path(filename).stem.replace("_", " ").replace("-", " ")
            chunks = chunk_pages(
                pages=pages,
                chunk_size=cfg.chunk_size,
                chunk_overlap=cfg.chunk_overlap,
                document_id=doc_id,
                book_title=book_title,
                author="",
                source_file=filename,
            )

            if not chunks:
                failed += 1
                results.append({"file": filename, "status": "no_chunks", "chunks": 0})
                os.unlink(local_path)
                continue

            # Step: embedding
            task.update_state(state="PROGRESS", meta={
                "progress": file_base + file_slice * 0.6,
                "current_file": filename, "step": "embedding",
                "processed": processed, "failed": failed, "skipped": skipped, "total": total,
            })

            # Embed
            embeddings = embedder.embed_chunks(chunks)

            # Sparse vectors
            sparse_encoder = BM25SparseEncoder()
            sparse_encoder.fit(chunks)
            sparse_vectors = [sparse_encoder.encode(chunk.text) for chunk in chunks]

            # Step: storing
            task.update_state(state="PROGRESS", meta={
                "progress": file_base + file_slice * 0.8,
                "current_file": filename, "step": "storing",
                "processed": processed, "failed": failed, "skipped": skipped, "total": total,
            })

            # Upsert to Qdrant
            point_ids = await vector_store.upsert_chunks(chunks, embeddings, sparse_vectors)

            # Build graph
            document = IngestedDocument(
                id=doc_id,
                filename=filename,
                book_title=book_title,
                author="",
                language=pages[0].language if pages else Language.UNKNOWN,
                total_chunks=len(chunks),
                status=IngestionStatus.COMPLETED,
            )
            graph_builder = GraphBuilder(graph_store)
            await graph_builder.build_document_graph(document, chunks)

            # Mark as ingested in registry
            await registry.mark_ingested(
                file_id=file_id,
                filename=filename,
                language=language_code,
                total_chunks=len(chunks),
                document_id=doc_id,
            )

            await upsert_ingestion_record(
                filename=filename,
                gdrive_file_id=file_id,
                book_title=book_title,
                author="",
                language=(pages[0].language.value if pages else language_code),
                chunk_count=len(chunks),
                file_size_bytes=os.path.getsize(local_path) if os.path.exists(local_path) else 0,
                status="completed",
            )
            await save_chunk_metadata(filename, book_title, "", chunks, point_ids)

            processed += 1
            results.append({"file": filename, "status": "success", "chunks": len(chunks)})

            # Cleanup temp file
            os.unlink(local_path)

        except Exception as exc:
            failed += 1
            results.append({
                "file": filename,
                "status": "failed",
                "error": f"{type(exc).__name__}: {exc}",
            })
            structlog.get_logger().error(
                "batch_file_failed",
                file=filename,
                error=str(exc),
                traceback=traceback.format_exc(),
            )

    await graph_store.close()
    await registry.close()

    return {
        "total": total,
        "processed": processed,
        "failed": failed,
        "skipped": skipped,
        "results": results,
    }


# ━━━ Auto-Sync from Google Drive (Celery Beat) ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


@celery_app.task(bind=True, name="auto_sync_gdrive")
def auto_sync_gdrive(self):
    """
    Periodic task: automatically scan Google Drive for new files and ingest them.
    Runs via Celery Beat schedule (default: every 24 hours).
    Skips gracefully if Google Drive is not configured.
    """
    import asyncio
    import traceback

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        result = loop.run_until_complete(_run_auto_sync(self))
        return result
    except Exception as exc:
        self.update_state(
            state="FAILURE",
            meta={"error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()},
        )
        raise
    finally:
        loop.close()


async def _run_auto_sync(task):
    """Auto-sync logic: scan Drive, filter new files, dispatch batch task."""
    from app.config import get_settings
    from app.services.external.gdrive_service import GoogleDriveService
    from app.services.ingestion_registry import IngestionRegistry
    from app.services.stores.vector_store import VectorStore

    cfg = get_settings()

    # Skip if Drive not configured
    if not cfg.gdrive_credentials_path or not cfg.gdrive_folder_id:
        return {"status": "skipped", "reason": "Google Drive not configured"}

    try:
        gdrive = GoogleDriveService(cfg.gdrive_credentials_path, cfg.gdrive_folder_id)
        gdrive.connect()
        all_files = gdrive.list_all_files()
    except Exception as e:
        return {"status": "error", "reason": f"Drive connection failed: {e}"}

    registry = IngestionRegistry(cfg)
    vector_store = VectorStore(cfg)
    await vector_store.initialize()

    existing_in_qdrant = await vector_store.get_all_source_files()

    files_to_process = []
    for drive_file in all_files:
        if drive_file.name in existing_in_qdrant:
            await registry.mark_ingested(
                file_id=drive_file.file_id,
                filename=drive_file.name,
                language=drive_file.language,
                total_chunks=0,
                document_id="backfilled",
            )
            continue

        # Re-process if registry is stale and file isn't in Qdrant.
        if await registry.is_ingested(drive_file.file_id) or await registry.is_filename_ingested(drive_file.name):
            files_to_process.append(drive_file)
            continue

        files_to_process.append(drive_file)

    await registry.close()

    if not files_to_process:
        return {"status": "no_new_files", "total_scanned": len(all_files)}

    # Dispatch batch ingestion (reuse existing task)
    file_list = [
        {
            "file_id": f.file_id,
            "name": f.name,
            "language": f.language,
            "format_folder": f.format_folder,
        }
        for f in files_to_process
    ]

    batch_task = batch_ingest_gdrive.delay(file_list=file_list)

    structlog.get_logger().info(
        "auto_sync_dispatched",
        total_scanned=len(all_files),
        new_files=len(files_to_process),
        batch_task_id=batch_task.id,
    )

    return {
        "status": "dispatched",
        "batch_task_id": batch_task.id,
        "total_scanned": len(all_files),
        "new_files": len(files_to_process),
    }
