"""
Semantic chunking – split extracted page content into overlapping chunks
with metadata for retrieval.
"""

from __future__ import annotations

import re
import uuid
from typing import Sequence

from app.ingestion.processor import PageContent
from app.models.schemas import ChunkMetadata, DocumentChunk, Language

import structlog

logger = structlog.get_logger(__name__)


def _split_sentences(text: str) -> list[str]:
    """Split text into sentences, handling Urdu/Hindi/English."""
    # Split on sentence-ending punctuation (period, Urdu full-stop ۔, Hindi danda ।, !, ?)
    parts = re.split(r'(?<=[.!?۔।])\s+', text)
    return [p.strip() for p in parts if p.strip()]


def _estimate_tokens(text: str) -> int:
    """Rough token estimate (1 token ≈ 4 chars for English, ~2-3 for Urdu/Hindi)."""
    return max(1, len(text) // 3)


def chunk_pages(
    pages: Sequence[PageContent],
    chunk_size: int = 512,
    chunk_overlap: int = 64,
    document_id: str = "",
    book_title: str = "",
    author: str = "",
    source_file: str = "",
) -> list[DocumentChunk]:
    """
    Split pages into semantically coherent chunks.

    Strategy:
    1. Split each page into sentences.
    2. Accumulate sentences until we reach chunk_size tokens.
    3. Create overlapping windows (chunk_overlap tokens from previous chunk).
    """
    chunks: list[DocumentChunk] = []
    chunk_index = 0

    for page in pages:
        sentences = _split_sentences(page.text)
        if not sentences:
            continue

        current_sentences: list[str] = []
        current_tokens = 0

        for sentence in sentences:
            sent_tokens = _estimate_tokens(sentence)

            if current_tokens + sent_tokens > chunk_size and current_sentences:
                # Emit a chunk
                chunk_text = " ".join(current_sentences)
                chunk_id = f"{document_id}_{chunk_index}" if document_id else str(uuid.uuid4())

                chunks.append(DocumentChunk(
                    id=chunk_id,
                    text=chunk_text,
                    metadata=ChunkMetadata(
                        book_title=book_title,
                        author=author,
                        chapter="",  # can be enriched later via TOC parsing
                        page_number=page.page_number,
                        language=page.language,
                        source_file=source_file,
                        chunk_index=chunk_index,
                    ),
                ))
                chunk_index += 1

                # Overlap: keep last few sentences whose total tokens ≤ chunk_overlap
                overlap_sentences: list[str] = []
                overlap_tokens = 0
                for s in reversed(current_sentences):
                    st = _estimate_tokens(s)
                    if overlap_tokens + st > chunk_overlap:
                        break
                    overlap_sentences.insert(0, s)
                    overlap_tokens += st

                current_sentences = overlap_sentences
                current_tokens = overlap_tokens

            current_sentences.append(sentence)
            current_tokens += sent_tokens

        # Emit remaining sentences as a chunk
        if current_sentences:
            chunk_text = " ".join(current_sentences)
            chunk_id = f"{document_id}_{chunk_index}" if document_id else str(uuid.uuid4())

            chunks.append(DocumentChunk(
                id=chunk_id,
                text=chunk_text,
                metadata=ChunkMetadata(
                    book_title=book_title,
                    author=author,
                    chapter="",
                    page_number=page.page_number,
                    language=page.language,
                    source_file=source_file,
                    chunk_index=chunk_index,
                ),
            ))
            chunk_index += 1

    logger.info("chunking_complete", total_chunks=len(chunks), source=source_file)
    return chunks
