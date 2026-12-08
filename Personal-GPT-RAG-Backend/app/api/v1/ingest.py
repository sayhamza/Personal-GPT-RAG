"""
Ingestion API — file upload, ingestion status, KB management, and WebSocket progress.
"""

from __future__ import annotations

import csv
import io
import uuid
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select

from app.auth import get_verified_user
from app.config import Settings
from app.database import async_session_factory
from app.dependencies import get_config
from app.errors import path_traversal, resource_not_found
from app.middleware.idempotency import IdempotencyResult, get_idempotency
from app.models.db_models import DocumentChunk, IngestionRecord, User
from app.models.schemas import (
    IngestionStatus,
    IngestionStatusResponse,
    Language,
    UploadResponse,
)

import structlog

logger = structlog.get_logger(__name__)

router = APIRouter(tags=["ingestion"])

_ALLOWED_EXTENSIONS = {".pdf", ".txt", ".epub", ".mobi", ".doc", ".docx"}


@router.post(
    "/upload",
    response_model=UploadResponse,
    summary="Upload document for ingestion",
    description="Upload a document file (.pdf, .txt, .epub, .mobi, .doc, .docx) to be chunked, embedded, and indexed.",
    responses={
        400: {"description": "Unsupported file type"},
        401: {"description": "Not authenticated"},
        403: {"description": "Email not verified"},
        413: {"description": "File too large"},
        429: {"description": "Rate limit exceeded"},
    },
)
async def upload_file(
    file: UploadFile = File(...),
    book_title: str = Form(""),
    author: str = Form(""),
    language: str | None = Form(None),
    config: Settings = Depends(get_config),
    current_user: User = Depends(get_verified_user),
    idempotency: IdempotencyResult = Depends(get_idempotency),
):
    """Upload a document for ingestion."""
    from fastapi.responses import JSONResponse

    # Return cached response if idempotent retry
    if idempotency.is_cached:
        return JSONResponse(content=idempotency.cached_response)

    # Validate file extension
    ext = Path(file.filename).suffix.lower()
    if ext not in _ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Allowed: {', '.join(_ALLOWED_EXTENSIONS)}",
        )

    # Validate file size
    max_size = config.max_upload_size_mb * 1024 * 1024
    content = await file.read()
    if len(content) > max_size:
        raise HTTPException(
            status_code=413,
            detail=f"File too large. Maximum size: {config.max_upload_size_mb}MB",
        )

    # Save file to disk
    file_id = str(uuid.uuid4())
    safe_filename = f"{file_id}{ext}"
    file_path = config.upload_path / safe_filename

    with open(file_path, "wb") as f:
        f.write(content)

    logger.info("file_uploaded", filename=file.filename, size=len(content), file_id=file_id)

    # Parse language
    lang = None
    if language:
        try:
            lang = Language(language)
        except ValueError:
            pass

    # Dispatch Celery task
    from app.workers.ingest_tasks import ingest_document
    task = ingest_document.delay(
        file_path=str(file_path),
        original_filename=file.filename,
        book_title=book_title or Path(file.filename).stem,
        author=author,
        language=lang.value if lang else None,
    )

    response = UploadResponse(
        task_id=task.id,
        filename=file.filename,
        status=IngestionStatus.PENDING,
    )

    # Cache response for idempotent retries
    await idempotency.store_response(response.model_dump(mode="json"))

    return response


@router.get("/ingest-status/{task_id}", response_model=IngestionStatusResponse)
async def get_ingestion_status(task_id: str, _user: User = Depends(get_verified_user)):
    """Check the status of an ingestion task."""
    from app.workers.celery_app import celery_app

    result = celery_app.AsyncResult(task_id)

    if result.state == "PENDING":
        return IngestionStatusResponse(
            task_id=task_id,
            status=IngestionStatus.PENDING,
        )
    elif result.state == "PROGRESS":
        info = result.info or {}
        return IngestionStatusResponse(
            task_id=task_id,
            status=IngestionStatus.PROCESSING,
            progress=info.get("progress", 0.0),
            total_chunks=info.get("total_chunks", 0),
        )
    elif result.state == "SUCCESS":
        info = result.result or {}
        return IngestionStatusResponse(
            task_id=task_id,
            status=IngestionStatus.COMPLETED,
            progress=1.0,
            total_chunks=info.get("total_chunks", 0),
        )
    elif result.state == "STARTED":
        return IngestionStatusResponse(
            task_id=task_id,
            status=IngestionStatus.PROCESSING,
            progress=0.05,
        )
    elif result.state == "FAILURE":
        info = result.info if isinstance(result.info, dict) else {}
        error_msg = info.get("error", str(result.result) if result.result else "Unknown error")
        return IngestionStatusResponse(
            task_id=task_id,
            status=IngestionStatus.FAILED,
            error=error_msg,
        )
    else:
        return IngestionStatusResponse(
            task_id=task_id,
            status=IngestionStatus.FAILED,
            error=f"Unexpected task state: {result.state}",
        )


@router.get("/batch-status/{task_id}")
async def get_batch_status(task_id: str, _user: User = Depends(get_verified_user)):
    """Get detailed stats for a batch ingestion task (processed, failed, current file, etc.)."""
    from app.workers.celery_app import celery_app

    result = celery_app.AsyncResult(task_id)

    if result.state == "PENDING":
        return {"task_id": task_id, "status": "pending"}
    elif result.state == "PROGRESS":
        info = result.info or {}
        return {
            "task_id": task_id,
            "status": "processing",
            "progress": round(info.get("progress", 0.0) * 100, 1),
            "current_file": info.get("current_file", ""),
            "step": info.get("step", ""),
            "processed": info.get("processed", 0),
            "failed": info.get("failed", 0),
            "skipped": info.get("skipped", 0),
            "total": info.get("total", 0),
        }
    elif result.state == "SUCCESS":
        info = result.result or {}
        return {
            "task_id": task_id,
            "status": "completed",
            "progress": 100.0,
            "total": info.get("total", 0),
            "processed": info.get("processed", 0),
            "failed": info.get("failed", 0),
            "skipped": info.get("skipped", 0),
            "results": info.get("results", []),
        }
    elif result.state == "FAILURE":
        info = result.info if isinstance(result.info, dict) else {}
        return {
            "task_id": task_id,
            "status": "failed",
            "error": info.get("error", str(result.result) if result.result else "Unknown"),
        }
    else:
        return {"task_id": task_id, "status": result.state}


# Ã¢â€ÂÃ¢â€ÂÃ¢â€Â Batch Ingestion from Google Drive Ã¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€Â


class BatchIngestionRequest(BaseModel):
    force_reingest: bool = Field(
        default=False,
        description="If true, re-ingest files even if already processed",
    )


class BatchIngestionResponse(BaseModel):
    task_id: str
    total_files_found: int
    files_already_ingested: int
    eligible_files: int
    files_to_process: int


class IngestionRegistryResponse(BaseModel):
    total_ingested: int
    files: list[dict]


@router.post("/gdrive/sync", response_model=BatchIngestionResponse)
async def sync_from_gdrive(
    request: BatchIngestionRequest | None = None,
    config: Settings = Depends(get_config),
    current_user: User = Depends(get_verified_user),
):
    """
    Scan Google Drive knowledge base folder and ingest new files.
    Skips files that have already been ingested (deduplication).
    """
    if not config.gdrive_credentials_path or not config.gdrive_folder_id:
        raise HTTPException(
            status_code=400,
            detail="Google Drive not configured. Set GDRIVE_CREDENTIALS_PATH and GDRIVE_FOLDER_ID in .env",
        )

    from app.services.external.gdrive_service import GoogleDriveService
    from app.services.ingestion_registry import IngestionRegistry
    from app.services.stores.vector_store import VectorStore

    force = request.force_reingest if request else False

    # Connect to Drive and list all files
    gdrive = GoogleDriveService(config.gdrive_credentials_path, config.gdrive_folder_id)
    _MAX_BATCH_FILES = 500
    gdrive.connect()
    all_files = gdrive.list_all_files()

    # Check deduplication (registry + Qdrant fallback)
    registry = IngestionRegistry(config)
    vector_store = VectorStore(config)
    await vector_store.initialize()

    # Pre-fetch all source files from Qdrant for fast lookup
    existing_in_qdrant = await vector_store.get_all_source_files()

    files_to_process = []
    already_ingested = 0

    for drive_file in all_files:
        if not force and drive_file.name in existing_in_qdrant:
            # Backfill registry for future fast lookups
            await registry.mark_ingested(
                file_id=drive_file.file_id,
                filename=drive_file.name,
                language=drive_file.language,
                total_chunks=0,
                document_id="backfilled",
            )
            already_ingested += 1
            continue

        # If registry says ingested but it's missing from index, re-process it.
        if not force and (
            await registry.is_ingested(drive_file.file_id)
            or await registry.is_filename_ingested(drive_file.name)
        ):
            files_to_process.append(drive_file)
            continue

        files_to_process.append(drive_file)

    await registry.close()

    if not files_to_process:
        return BatchIngestionResponse(
            task_id="",
            total_files_found=len(all_files),
            files_already_ingested=already_ingested,
            eligible_files=0,
            files_to_process=0,
        )

    # Enforce batch file count limit
    if len(files_to_process) > _MAX_BATCH_FILES:
        raise HTTPException(
            status_code=400,
            detail=f"Too many files ({len(files_to_process)}). Maximum batch size is {_MAX_BATCH_FILES}.",
        )

    # Dispatch batch celery task
    from app.workers.batch_tasks import batch_ingest_gdrive

    file_list = [
        {
            "file_id": f.file_id,
            "name": f.name,
            "language": f.language,
            "format_folder": f.format_folder,
        }
        for f in files_to_process
    ]

    task = batch_ingest_gdrive.delay(file_list=file_list)

    logger.info(
        "batch_ingestion_started",
        total=len(all_files),
        new=len(files_to_process),
        skipped=already_ingested,
    )

    return BatchIngestionResponse(
        task_id=task.id,
        total_files_found=len(all_files),
        files_already_ingested=already_ingested,
        eligible_files=len(files_to_process),
        files_to_process=len(files_to_process),
    )


@router.get("/gdrive/status")
async def gdrive_ingestion_registry(config: Settings = Depends(get_config), _user: User = Depends(get_verified_user)):
    """View all ingested files from the registry."""
    from app.services.ingestion_registry import IngestionRegistry

    registry = IngestionRegistry(config)
    records = await registry.get_all_ingested()
    count = len(records)
    await registry.close()

    return IngestionRegistryResponse(total_ingested=count, files=records)


@router.get("/knowledge-base/stats")
async def get_knowledge_base_stats(
    page: int = Query(1, ge=1, description="Page number (1-indexed)"),
    page_size: int = Query(50, ge=10, le=200, description="Documents per page"),
    language: Optional[str] = Query(None, description="Filter by language code"),
    search: Optional[str] = Query(None, description="Search in filenames"),
    config: Settings = Depends(get_config),
    _user: User = Depends(get_verified_user),
):
    """
    Get paginated knowledge base statistics:
    - Total documents and chunks
    - Breakdown by language
    - Paginated list of documents with metadata
    """
    from app.services.stores.vector_store import VectorStore

    vector_store = VectorStore(config)
    await vector_store.initialize()

    result = await vector_store.get_documents_paginated(
        page=page,
        page_size=page_size,
        language=language,
        search=search,
    )

    indexed_filenames = await vector_store.get_all_source_files()

    async with async_session_factory() as db:
        total_ingestion_records = int(
            (await db.execute(select(func.count(IngestionRecord.id)))).scalar() or 0
        )
        completed_ingestion_records = int(
            (
                await db.execute(
                    select(func.count(IngestionRecord.id)).where(
                        IngestionRecord.status == "completed"
                    )
                )
            ).scalar()
            or 0
        )
        if indexed_filenames:
            indexed_ingestion_records = int(
                (
                    await db.execute(
                        select(func.count(IngestionRecord.id)).where(
                            IngestionRecord.filename.in_(list(indexed_filenames))
                        )
                    )
                ).scalar()
                or 0
            )
        else:
            indexed_ingestion_records = 0

    result.update(
        {
            "ingestion_records_total": total_ingestion_records,
            "ingestion_records_completed": completed_ingestion_records,
            "ingestion_records_indexed": indexed_ingestion_records,
            "ingestion_records_missing_from_index": max(
                completed_ingestion_records - indexed_ingestion_records,
                0,
            ),
        }
    )

    return result


# Ã¢â€ÂÃ¢â€ÂÃ¢â€Â Document Preview Ã¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€Â


@router.get("/knowledge-base/preview/{source_file:path}")
async def preview_document(
    source_file: str,
    limit: int = Query(10, ge=1, le=50, description="Number of chunks to return"),
    offset: Optional[str] = Query(None, description="Pagination offset ID"),
    config: Settings = Depends(get_config),
    _user: User = Depends(get_verified_user),
):
    """
    Get a preview of a document's chunks for inspection.
    Returns paginated text chunks ordered by chunk_index.
    """
    from app.services.stores.vector_store import VectorStore

    # Path traversal protection
    if ".." in source_file or source_file.startswith("/") or source_file.startswith("\\"):
        raise path_traversal()

    vector_store = VectorStore(config)
    await vector_store.initialize()

    # Verify document exists
    exists = await vector_store.is_source_file_ingested(source_file)
    if not exists:
        raise resource_not_found("Document")

    chunks, next_offset = await vector_store.get_chunks_by_source_file(
        source_file=source_file,
        limit=limit,
        offset_id=offset,
    )

    return {
        "source_file": source_file,
        "chunks": chunks,
        "next_offset": next_offset,
        "has_more": next_offset is not None,
    }


# Ã¢â€ÂÃ¢â€ÂÃ¢â€Â Delete / Re-Ingest Document Ã¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€Â


class DeleteDocumentRequest(BaseModel):
    source_file: str = Field(..., description="Filename of the document to delete")
    reingest: bool = Field(
        default=False,
        description="If true, re-ingest from Google Drive after deletion",
    )


@router.delete("/knowledge-base/document")
async def delete_document(
    request: DeleteDocumentRequest,
    config: Settings = Depends(get_config),
    current_user: User = Depends(get_verified_user),
):
    """
    Delete all chunks of a document from Qdrant + Neo4j + registry.
    Optionally re-ingest from Google Drive.
    """
    from app.services.stores.vector_store import VectorStore

    # Validate document exists
    vector_store = VectorStore(config)
    await vector_store.initialize()

    exists = await vector_store.is_source_file_ingested(request.source_file)
    if not exists:
        raise HTTPException(
            status_code=404,
            detail=f"Document '{request.source_file}' not found in knowledge base",
        )

    if request.reingest:
        # Dispatch async task for delete + re-ingest
        from app.workers.reingest_tasks import reingest_document
        task = reingest_document.delay(source_file=request.source_file)
        return {
            "status": "reingest_started",
            "task_id": task.id,
            "source_file": request.source_file,
        }
    else:
        # Synchronous delete (fast with payload indexes)
        deleted_count = await vector_store.delete_by_source_file(request.source_file)

        # Delete from Neo4j
        from app.services.stores.graph_store import GraphStore
        graph_store = GraphStore(config)
        try:
            await graph_store.initialize()
            async with graph_store.driver.session() as session:
                book_title = request.source_file.rsplit(".", 1)[0].replace("_", " ").replace("-", " ")
                await session.run(
                    """
                    MATCH (b:Book)
                    WHERE b.filename = $sf OR b.title = $title
                    OPTIONAL MATCH (b)-[:HAS_CHUNK]->(c:Chunk)
                    DETACH DELETE c, b
                    """,
                    sf=request.source_file,
                    title=book_title,
                )
            await graph_store.close()
        except Exception as e:
            logger.warning("graph_delete_error", error=str(e))

        # Delete from registry
        from app.services.ingestion_registry import IngestionRegistry
        registry = IngestionRegistry(config)
        records = await registry.get_all_ingested()
        for record in records:
            if record.get("filename") == request.source_file:
                await registry.remove_record(record["file_id"])
                break
        await registry.close()

        # Delete from MySQL ingestion tracking tables
        async with async_session_factory() as db:
            rec_result = await db.execute(
                select(IngestionRecord).where(IngestionRecord.filename == request.source_file)
            )
            rec = rec_result.scalar_one_or_none()
            if rec:
                await db.execute(
                    delete(DocumentChunk).where(DocumentChunk.ingestion_id == rec.id)
                )
                await db.delete(rec)
                await db.commit()

        # Invalidate cached RAG responses (documents changed)
        from app.dependencies import get_session_service
        try:
            ss = await get_session_service()
            await ss.invalidate_cache()
        except Exception:
            pass

        return {
            "status": "deleted",
            "source_file": request.source_file,
            "deleted_chunks": deleted_count,
        }


# Ã¢â€ÂÃ¢â€ÂÃ¢â€Â Export Knowledge Base as CSV Ã¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€Â


@router.get("/knowledge-base/export")
async def export_knowledge_base_csv(config: Settings = Depends(get_config), _user: User = Depends(get_verified_user)):
    """
    Export the full knowledge base inventory as a CSV file.
    Includes: filename, book_title, author, language, chunk_count.
    """
    from app.services.stores.vector_store import VectorStore

    vector_store = VectorStore(config)
    await vector_store.initialize()

    # Get all document stats (no pagination for export)
    result = await vector_store.get_documents_paginated(page=1, page_size=100000)
    documents = result["documents"]

    # Generate CSV in memory
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["filename", "book_title", "author", "language", "chunks"])

    for doc in documents:
        writer.writerow([
            doc["filename"],
            doc["book_title"],
            doc["author"],
            doc["language"],
            doc["chunks"],
        ])

    output.seek(0)

    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=knowledge_base_export.csv"},
    )


# Ã¢â€ÂÃ¢â€ÂÃ¢â€Â Admin: Reset All Embeddings Ã¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€Â


class ResetEmbeddingsRequest(BaseModel):
    confirm: bool = Field(
        default=False,
        description="Must be true to confirm deletion of ALL embeddings and ingestion data",
    )


@router.post("/admin/reset-embeddings")
async def reset_all_embeddings(
    request: ResetEmbeddingsRequest,
    config: Settings = Depends(get_config),
    current_user: User = Depends(get_verified_user),
):
    """
    Ã¢Å¡Â Ã¯Â¸Â ADMIN ONLY - DELETE ALL EMBEDDINGS AND INGESTION DATA
    
    This will:
    1. Clear all chunks from Qdrant vector store
    2. Clear all ingestion_records and document_chunks from MySQL
    3. Clear Redis registry
    4. Clear Neo4j knowledge graph (all books)
    
    This is irreversible. Use force_reingest=true on next Google Drive sync to re-ingest all files.
    """
    if current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    
    if not request.confirm:
        raise HTTPException(
            status_code=400,
            detail='Must set confirm=true to execute reset. This deletes ALL embeddings and ingestion data.'
        )
    
    from app.services.stores.vector_store import VectorStore
    from app.services.stores.graph_store import GraphStore
    from app.services.ingestion_registry import IngestionRegistry
    stats = {
        "qdrant_points_deleted": 0,
        "mysql_ingestion_records_deleted": 0,
        "mysql_document_chunks_deleted": 0,
        "redis_registry_cleared": 0,
        "neo4j_books_deleted": 0,
        "errors": [],
    }
    
    try:
        # 1. Clear Qdrant: Delete all points from collection
        vector_store = VectorStore(config)
        await vector_store.initialize()
        
        all_source_files = await vector_store.get_all_source_files()
        for source_file in all_source_files:
            deleted = await vector_store.delete_by_source_file(source_file)
            stats["qdrant_points_deleted"] += deleted
        
        logger.info("reset_qdrant_completed", points_deleted=stats["qdrant_points_deleted"])
    except Exception as e:
        stats["errors"].append(f"Qdrant error: {str(e)}")
        logger.warning("reset_qdrant_failed", error=str(e))
    
    try:
        # 2. Clear MySQL: Delete all ingestion records and chunk metadata
        async with async_session_factory() as db:
            chunk_count = await db.execute(delete(DocumentChunk))
            await db.commit()
            stats["mysql_document_chunks_deleted"] = chunk_count.rowcount
            
            record_count = await db.execute(delete(IngestionRecord))
            await db.commit()
            stats["mysql_ingestion_records_deleted"] = record_count.rowcount
        
        logger.info(
            "reset_mysql_completed",
            ingestion_records=stats["mysql_ingestion_records_deleted"],
            document_chunks=stats["mysql_document_chunks_deleted"],
        )
    except Exception as e:
        stats["errors"].append(f"MySQL error: {str(e)}")
        logger.warning("reset_mysql_failed", error=str(e))
    
    try:
        # 3. Clear Redis registry
        registry = IngestionRegistry(config)
        records = await registry.get_all_ingested()
        for record in records:
            await registry.remove_record(record["file_id"])
        stats["redis_registry_cleared"] = len(records)
        await registry.close()
        
        logger.info("reset_redis_completed", records_cleared=stats["redis_registry_cleared"])
    except Exception as e:
        stats["errors"].append(f"Redis error: {str(e)}")
        logger.warning("reset_redis_failed", error=str(e))
    
    try:
        # 4. Clear Neo4j: Delete all books and their chunks
        graph_store = GraphStore(config)
        await graph_store.initialize()
        
        if graph_store.driver:
            async with graph_store.driver.session() as session:
                result = await session.run(
                    """
                    MATCH (b:Book)
                    OPTIONAL MATCH (b)-[:HAS_CHUNK]->(c:Chunk)
                    WITH count(b) as book_count
                    MATCH (b:Book)
                    OPTIONAL MATCH (b)-[:HAS_CHUNK]->(c:Chunk)
                    DETACH DELETE c, b
                    RETURN book_count
                    """
                )
                records = await result.data()
                if records:
                    stats["neo4j_books_deleted"] = records[0].get("book_count", 0)
            
            await graph_store.close()
        
        logger.info("reset_neo4j_completed", books_deleted=stats["neo4j_books_deleted"])
    except Exception as e:
        stats["errors"].append(f"Neo4j error: {str(e)}")
        logger.warning("reset_neo4j_failed", error=str(e))
    
    return {
        "status": "completed",
        "message": "All embeddings and ingestion data have been reset. Use force_reingest=true on next Google Drive sync to re-populate.",
        "stats": stats,
    }


# Ã¢â€ÂÃ¢â€ÂÃ¢â€Â WebSocket Ã¢â‚¬â€œ Real-time Ingestion Progress Ã¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€Â


# Global set of connected progress WebSocket clients
_progress_clients: set[WebSocket] = set()


@router.websocket("/ws/ingestion-progress/{task_id}")
async def ws_ingestion_progress(websocket: WebSocket, task_id: str):
    """
    WebSocket endpoint for real-time ingestion progress updates.
    Sends JSON messages with task state every 2 seconds.
    Closes automatically when the task completes or fails.
    """
    import asyncio
    import json

    await websocket.accept()
    _progress_clients.add(websocket)

    try:
        from app.workers.celery_app import celery_app

        consecutive_errors = 0
        max_errors = 10

        while True:
            try:
                result = celery_app.AsyncResult(task_id)
                state = result.state
                info = result.info if isinstance(result.info, dict) else {}

                if state == "PENDING":
                    msg = {"status": "pending", "task_id": task_id}
                elif state == "STARTED":
                    msg = {"status": "started", "task_id": task_id, "progress": 5}
                elif state == "PROGRESS":
                    msg = {
                        "status": "processing",
                        "task_id": task_id,
                        "progress": round((info.get("progress", 0.0)) * 100, 1),
                        "current_file": info.get("current_file", ""),
                        "step": info.get("step", ""),
                        "processed": info.get("processed", 0),
                        "failed": info.get("failed", 0),
                        "skipped": info.get("skipped", 0),
                        "total": info.get("total", 0),
                        "deleted_chunks": info.get("deleted_chunks"),
                        "source_file": info.get("source_file"),
                    }
                elif state == "SUCCESS":
                    result_data = result.result or {}
                    msg = {
                        "status": "completed",
                        "task_id": task_id,
                        "progress": 100,
                        **result_data,
                    }
                    await websocket.send_json(msg)
                    break  # Task done, close connection
                elif state == "FAILURE":
                    error_msg = info.get("error", str(result.result) if result.result else "Unknown error")
                    msg = {
                        "status": "failed",
                        "task_id": task_id,
                        "error": error_msg,
                    }
                    await websocket.send_json(msg)
                    break  # Task failed, close connection
                else:
                    msg = {"status": state.lower(), "task_id": task_id}

                await websocket.send_json(msg)
                consecutive_errors = 0

            except WebSocketDisconnect:
                break
            except Exception as e:
                consecutive_errors += 1
                if consecutive_errors >= max_errors:
                    await websocket.send_json({
                        "status": "error",
                        "task_id": task_id,
                        "error": f"Progress monitoring failed: {e}",
                    })
                    break

            # Poll every 2 seconds
            await asyncio.sleep(2)

    except WebSocketDisconnect:
        pass
    finally:
        _progress_clients.discard(websocket)
        try:
            await websocket.close()
        except Exception:
            pass
