"""
Database helper utilities shared across worker tasks.
"""

from __future__ import annotations

import structlog

logger = structlog.get_logger(__name__)


async def save_chunk_metadata(filename, book_title, author, chunks, point_ids):
    """Persist chunk metadata to MySQL document_chunks table."""
    from sqlalchemy import delete, select
    from app.database import async_session_factory
    from app.models.db_models import IngestionRecord, DocumentChunk

    try:
        async with async_session_factory() as db:
            # Find the ingestion record for this file
            result = await db.execute(
                select(IngestionRecord).where(IngestionRecord.filename == filename)
            )
            record = result.scalar_one_or_none()
            if not record:
                logger.warning("chunk_metadata_skip_no_ingestion_record", filename=filename)
                return

            # Replace old chunk rows for this ingestion record to avoid duplicates.
            await db.execute(
                delete(DocumentChunk).where(DocumentChunk.ingestion_id == record.id)
            )

            for chunk, pid in zip(chunks, point_ids):
                row = DocumentChunk(
                    qdrant_point_id=str(pid),
                    ingestion_id=record.id,
                    book_title=book_title or "",
                    author=author or "",
                    page_number=chunk.metadata.page_number,
                    chunk_index=chunk.metadata.chunk_index,
                    language=chunk.metadata.language.value,
                    char_count=len(chunk.text),
                    preview=chunk.text[:500],
                )
                db.add(row)
            await db.commit()
            logger.info("chunk_metadata_saved", filename=filename, count=len(point_ids))
    except Exception as e:
        logger.warning("chunk_metadata_save_failed", error=str(e))


async def upsert_ingestion_record(
    *,
    filename: str,
    gdrive_file_id: str = "",
    book_title: str = "",
    author: str = "",
    language: str = "",
    chunk_count: int = 0,
    file_size_bytes: int = 0,
    status: str = "completed",
):
    """Create or update MySQL ingestion record for a document."""
    from sqlalchemy import select
    from app.database import async_session_factory
    from app.models.db_models import IngestionRecord

    try:
        async with async_session_factory() as db:
            result = await db.execute(
                select(IngestionRecord).where(IngestionRecord.filename == filename)
            )
            record = result.scalar_one_or_none()

            if record is None:
                record = IngestionRecord(
                    filename=filename,
                    gdrive_file_id=gdrive_file_id,
                    book_title=book_title or "",
                    author=author or "",
                    language=language or "",
                    chunk_count=chunk_count,
                    file_size_bytes=file_size_bytes,
                    status=status,
                )
                db.add(record)
            else:
                if gdrive_file_id:
                    record.gdrive_file_id = gdrive_file_id
                record.book_title = book_title or record.book_title or ""
                record.author = author or record.author or ""
                record.language = language or record.language or ""
                record.chunk_count = chunk_count
                record.file_size_bytes = file_size_bytes
                record.status = status

            await db.commit()
            logger.info(
                "ingestion_record_upserted",
                filename=filename,
                status=status,
                chunk_count=chunk_count,
            )
    except Exception as e:
        logger.warning("ingestion_record_upsert_failed", filename=filename, error=str(e))


async def remove_ingestion_record(filename: str) -> None:
    """Delete MySQL ingestion record and related chunk metadata for a document."""
    from sqlalchemy import delete, select
    from app.database import async_session_factory
    from app.models.db_models import DocumentChunk, IngestionRecord

    try:
        async with async_session_factory() as db:
            result = await db.execute(
                select(IngestionRecord).where(IngestionRecord.filename == filename)
            )
            record = result.scalar_one_or_none()
            if record is None:
                return

            await db.execute(
                delete(DocumentChunk).where(DocumentChunk.ingestion_id == record.id)
            )
            await db.delete(record)
            await db.commit()
    except Exception as e:
        logger.warning("ingestion_record_remove_failed", filename=filename, error=str(e))
