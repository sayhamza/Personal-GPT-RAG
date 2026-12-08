"""
Ingestion registry – tracks which files have already been ingested.
Uses Redis to store file metadata and prevent re-processing.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime

import redis.asyncio as aioredis

from app.config import Settings

import structlog

logger = structlog.get_logger(__name__)

REGISTRY_PREFIX = "ingested:"


class IngestionRegistry:
    """
    Tracks ingested files by their Google Drive file ID or content hash.
    Prevents duplicate processing of already-embedded documents.
    """

    def __init__(self, config: Settings):
        self._redis = aioredis.from_url(config.redis_url, decode_responses=True)

    async def is_ingested(self, file_id: str) -> bool:
        """Check if a file (by Drive ID or hash) has already been ingested."""
        return await self._redis.exists(f"{REGISTRY_PREFIX}{file_id}") > 0

    async def mark_ingested(
        self,
        file_id: str,
        filename: str,
        language: str,
        total_chunks: int,
        document_id: str,
    ) -> None:
        """Record that a file has been successfully ingested."""
        record = {
            "filename": filename,
            "language": language,
            "total_chunks": total_chunks,
            "document_id": document_id,
            "ingested_at": datetime.utcnow().isoformat(),
        }
        await self._redis.set(
            f"{REGISTRY_PREFIX}{file_id}",
            json.dumps(record),
        )
        # Also store a reverse mapping: filename → file_id
        await self._redis.set(
            f"{REGISTRY_PREFIX}name:{filename}",
            file_id,
        )
        logger.info("marked_ingested", file_id=file_id, filename=filename)

    async def is_filename_ingested(self, filename: str) -> bool:
        """Check if a file by name has already been ingested."""
        return await self._redis.exists(f"{REGISTRY_PREFIX}name:{filename}") > 0

    async def get_all_ingested(self) -> list[dict]:
        """Return all ingested file records."""
        records = []
        cursor = 0
        while True:
            cursor, keys = await self._redis.scan(
                cursor=cursor, match=f"{REGISTRY_PREFIX}[!n]*", count=100
            )
            for key in keys:
                if ":name:" in key:
                    continue
                data = await self._redis.get(key)
                if data:
                    record = json.loads(data)
                    record["file_id"] = key.removeprefix(REGISTRY_PREFIX)
                    records.append(record)
            if cursor == 0:
                break
        return records

    async def get_ingested_count(self) -> int:
        """Get count of ingested files."""
        count = 0
        cursor = 0
        while True:
            cursor, keys = await self._redis.scan(
                cursor=cursor, match=f"{REGISTRY_PREFIX}[!n]*", count=100
            )
            count += sum(1 for k in keys if ":name:" not in k)
            if cursor == 0:
                break
        return count

    async def remove_record(self, file_id: str) -> None:
        """Remove an ingestion record (to allow re-ingestion)."""
        data = await self._redis.get(f"{REGISTRY_PREFIX}{file_id}")
        if data:
            record = json.loads(data)
            await self._redis.delete(f"{REGISTRY_PREFIX}name:{record['filename']}")
        await self._redis.delete(f"{REGISTRY_PREFIX}{file_id}")

    async def close(self) -> None:
        await self._redis.close()
