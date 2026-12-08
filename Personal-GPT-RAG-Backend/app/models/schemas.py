"""
Pydantic schemas for requests, responses, documents and conversations.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


# ━━━ Enums ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

class Language(str, Enum):
    ENGLISH = "en"
    URDU = "ur"
    HINDI = "hi"
    ARABIC = "ar"
    ARABIC_URDU = "ar_ur"
    FARSI = "fa"
    FARSI_URDU = "fa_ur"
    ROMAN_URDU = "roman_ur"
    TAMIL = "ta"
    GUJARATI = "gu"
    UNKNOWN = "unknown"


class MessageRole(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class IngestionStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


# ━━━ Document / Chunk ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

class ChunkMetadata(BaseModel):
    book_title: str = ""
    author: str = ""
    chapter: str = ""
    page_number: int | None = None
    language: Language = Language.UNKNOWN
    source_file: str = ""
    chunk_index: int = 0


class DocumentChunk(BaseModel):
    id: str = Field(default="")
    text: str
    metadata: ChunkMetadata = Field(default_factory=ChunkMetadata)
    embedding: list[float] | None = None
    sparse_vector: dict[str, Any] | None = None  # {indices: [...], values: [...]}
    score: float = 0.0


class IngestedDocument(BaseModel):
    id: str
    filename: str
    book_title: str = ""
    author: str = ""
    language: Language = Language.UNKNOWN
    total_chunks: int = 0
    status: IngestionStatus = IngestionStatus.PENDING
    created_at: datetime = Field(default_factory=datetime.utcnow)


# ━━━ Chat / Conversation ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

class Citation(BaseModel):
    book_title: str
    chapter: str = ""
    page_number: int | None = None
    chunk_id: str = ""
    text_snippet: str = ""


class ChatMessage(BaseModel):
    role: MessageRole
    content: str
    citations: list[Citation] = Field(default_factory=list)
    confidence: float | None = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class Conversation(BaseModel):
    id: str
    title: str = "New Chat"
    messages: list[ChatMessage] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


# ━━━ API Requests ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

class QueryRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    conversation_id: str | None = None
    language: Language | None = None  # auto-detect if None


# ━━━ API Responses ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

class QueryResponse(BaseModel):
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    confidence: float = 0.0
    conversation_id: str = ""
    reasoning_trace: str = ""  # chain-of-thought (debug / advanced UI)
    sub_questions: list[str] = Field(default_factory=list)


class UploadResponse(BaseModel):
    task_id: str
    filename: str
    status: IngestionStatus = IngestionStatus.PENDING


class IngestionStatusResponse(BaseModel):
    task_id: str
    status: IngestionStatus
    progress: float = 0.0  # 0.0 – 1.0
    total_chunks: int = 0
    error: str | None = None


class ConversationListItem(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime | None = None
    message_count: int = 0
    last_message_preview: str = ""


class FeedbackRequest(BaseModel):
    conversation_id: str
    message_id: int
    rating: int = Field(..., ge=-1, le=1)  # -1 = down, 1 = up
    comment: str = ""


class FeedbackResponse(BaseModel):
    id: int
    rating: int
    created_at: datetime


class HealthResponse(BaseModel):
    status: str = "ok"
    qdrant: bool = False
    neo4j: bool = False
    redis: bool = False
    mysql: bool = False


# ━━━ WebSocket Messages ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

class WSIncoming(BaseModel):
    type: str = "query"  # "query" | "stop"
    question: str = ""
    conversation_id: str | None = None


class WSOutgoing(BaseModel):
    type: str  # "token" | "citations" | "done" | "error" | "reasoning"
    content: str = ""
    citations: list[Citation] = Field(default_factory=list)
    confidence: float | None = None
    conversation_id: str = ""
