"""
Redis-backed session and cache service with MySQL persistence for chat history.
"""

from __future__ import annotations

import json
from datetime import datetime

import redis.asyncio as aioredis
from sqlalchemy import select, delete, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database import async_session_factory
from app.models.db_models import Conversation as ConversationDB, ChatMessage as ChatMessageDB
from app.models.schemas import ChatMessage, Citation, Conversation, ConversationListItem, MessageRole

import structlog

logger = structlog.get_logger(__name__)

_CONV_PREFIX = "conv:"
_CONV_LIST_PREFIX = "convlist:"
_CACHE_PREFIX = "cache:"
_CACHE_TTL = 3600  # 1 hour


class SessionService:
    """Manages chat sessions and query caching via Redis."""

    def __init__(self, config: Settings):
        self._config = config
        self._redis: aioredis.Redis | None = None
        self._connected = False

    @property
    def is_connected(self) -> bool:
        return self._connected

    async def initialize(self) -> None:
        self._redis = aioredis.from_url(
            self._config.redis_url,
            decode_responses=True,
        )
        # Verify the connection actually works
        try:
            await self._redis.ping()
            self._connected = True
        except Exception:
            self._connected = False
        logger.info("redis_initialized", connected=self._connected)

    async def _safe_redis(self, coro, default=None):
        """Execute a Redis operation, returning default on failure."""
        if not self._connected or self._redis is None:
            return default
        try:
            return await coro
        except Exception as e:
            logger.warning("redis_operation_failed", error=str(e))
            return default

    # ── Conversations ──

    async def save_conversation(self, user_id: str, conversation: Conversation) -> None:
        """Persist a conversation to Redis, keyed by user."""
        if not self._connected or self._redis is None:
            return
        try:
            key = f"{_CONV_PREFIX}{user_id}:{conversation.id}"
            data = conversation.model_dump_json()
            await self._redis.set(key, data)
            list_key = f"{_CONV_LIST_PREFIX}{user_id}"
            await self._redis.sadd(list_key, conversation.id)
        except Exception as e:
            logger.warning("redis_save_conversation_failed", error=str(e))

    async def get_conversation(self, user_id: str, conversation_id: str) -> Conversation | None:
        """Load a conversation from Redis for a specific user, fall back to MySQL."""
        # Try Redis first
        if self._connected and self._redis:
            try:
                key = f"{_CONV_PREFIX}{user_id}:{conversation_id}"
                data = await self._redis.get(key)
                if data:
                    return Conversation.model_validate_json(data)
            except Exception as e:
                logger.warning("redis_get_conversation_failed", error=str(e))

        # Fall back to MySQL
        try:
            async with async_session_factory() as db:
                conv = await self._load_single_conversation_from_db(db, user_id, conversation_id)
            if conv:
                await self.save_conversation(user_id, conv)
            return conv
        except Exception as e:
            logger.warning("mysql_conv_load_failed", error=str(e))
            return None

    async def list_conversations(self, user_id: str) -> list[Conversation]:
        """List all conversations for a user. Try Redis first, fall back to MySQL."""
        conv_ids = set()
        if self._connected and self._redis:
            try:
                list_key = f"{_CONV_LIST_PREFIX}{user_id}"
                conv_ids = await self._redis.smembers(list_key)
            except Exception as e:
                logger.warning("redis_list_conversations_failed", error=str(e))

        conversations = []
        if conv_ids:
            for cid in conv_ids:
                conv = await self.get_conversation(user_id, cid)
                if conv:
                    conversations.append(conv)
        else:
            # Fall back to MySQL
            conversations = await self._load_conversations_from_db(user_id)
            # Re-populate Redis cache
            for conv in conversations:
                await self.save_conversation(user_id, conv)

        conversations.sort(key=lambda c: c.updated_at, reverse=True)
        return conversations

    async def list_conversation_summaries(self, user_id: str, limit: int = 50) -> list[ConversationListItem]:
        """Lightweight listing — returns metadata only (no full messages loaded)."""
        from sqlalchemy import func as sa_func, literal_column
        async with async_session_factory() as db:
            # Subquery to get message count and last message preview per conversation
            msg_stats = (
                select(
                    ChatMessageDB.conversation_id,
                    sa_func.count(ChatMessageDB.id).label("message_count"),
                    sa_func.max(ChatMessageDB.created_at).label("last_msg_time"),
                )
                .group_by(ChatMessageDB.conversation_id)
                .subquery()
            )

            result = await db.execute(
                select(
                    ConversationDB.id,
                    ConversationDB.title,
                    ConversationDB.created_at,
                    ConversationDB.updated_at,
                    sa_func.coalesce(msg_stats.c.message_count, 0).label("message_count"),
                )
                .outerjoin(msg_stats, ConversationDB.id == msg_stats.c.conversation_id)
                .where(ConversationDB.user_id == user_id, ConversationDB.is_deleted == False)  # noqa: E712
                .order_by(ConversationDB.updated_at.desc())
                .limit(limit)
            )
            rows = result.all()

            summaries = []
            for row in rows:
                # Get last message preview (single query per conv is acceptable for the slim list)
                preview = ""
                if row.message_count > 0:
                    last_msg = await db.execute(
                        select(ChatMessageDB.content)
                        .where(ChatMessageDB.conversation_id == row.id)
                        .order_by(ChatMessageDB.created_at.desc())
                        .limit(1)
                    )
                    content = last_msg.scalar_one_or_none()
                    if content:
                        preview = content[:100]

                summaries.append(ConversationListItem(
                    id=row.id,
                    title=row.title,
                    created_at=row.created_at,
                    updated_at=row.updated_at,
                    message_count=row.message_count,
                    last_message_preview=preview,
                ))
            return summaries

    async def _load_conversations_from_db(self, user_id: str) -> list[Conversation]:
        """Load all non-deleted conversations for a user from MySQL (optimized batch load)."""
        async with async_session_factory() as db:
            result = await db.execute(
                select(ConversationDB)
                .where(ConversationDB.user_id == user_id, ConversationDB.is_deleted == False)  # noqa: E712
                .order_by(ConversationDB.updated_at.desc())
                .limit(50)  # Cap to prevent loading hundreds of old conversations
            )
            conv_rows = result.scalars().all()
            if not conv_rows:
                return []

            # Batch-load all messages for these conversations in a single query
            conv_ids = [row.id for row in conv_rows]
            msg_result = await db.execute(
                select(ChatMessageDB)
                .where(ChatMessageDB.conversation_id.in_(conv_ids))
                .order_by(ChatMessageDB.conversation_id, ChatMessageDB.created_at.asc())
            )
            all_messages = msg_result.scalars().all()

            # Group messages by conversation_id
            messages_by_conv: dict[str, list] = {cid: [] for cid in conv_ids}
            for r in all_messages:
                metadata = json.loads(r.metadata_json) if r.metadata_json else {}
                citations = [Citation(**c) for c in metadata.get("citations", [])]
                messages_by_conv[r.conversation_id].append(ChatMessage(
                    role=MessageRole(r.role),
                    content=r.content,
                    citations=citations,
                    confidence=metadata.get("confidence"),
                    timestamp=r.created_at,
                ))

            conversations = []
            for row in conv_rows:
                conversations.append(Conversation(
                    id=row.id,
                    title=row.title,
                    messages=messages_by_conv.get(row.id, []),
                    created_at=row.created_at,
                    updated_at=row.updated_at,
                ))
            return conversations

    async def _load_single_conversation_from_db(
        self, db: AsyncSession, user_id: str, conversation_id: str
    ) -> Conversation | None:
        """Load a single conversation with messages from MySQL."""
        # Verify ownership
        conv_result = await db.execute(
            select(ConversationDB).where(
                ConversationDB.id == conversation_id,
                ConversationDB.user_id == user_id,
                ConversationDB.is_deleted == False,  # noqa: E712
            )
        )
        conv_row = conv_result.scalar_one_or_none()
        if not conv_row:
            return None

        # Load messages
        msg_result = await db.execute(
            select(ChatMessageDB)
            .where(ChatMessageDB.conversation_id == conversation_id)
            .order_by(ChatMessageDB.created_at.asc())
        )
        records = msg_result.scalars().all()

        messages = []
        for r in records:
            metadata = json.loads(r.metadata_json) if r.metadata_json else {}
            citations = [Citation(**c) for c in metadata.get("citations", [])]
            messages.append(ChatMessage(
                role=MessageRole(r.role),
                content=r.content,
                citations=citations,
                confidence=metadata.get("confidence"),
                timestamp=r.created_at,
            ))

        return Conversation(
            id=conversation_id,
            title=conv_row.title,
            messages=messages,
            created_at=conv_row.created_at,
            updated_at=conv_row.updated_at,
        )

    async def delete_conversation(self, user_id: str, conversation_id: str) -> None:
        """Delete a conversation and all its messages from Redis and MySQL (cascade)."""
        # Remove from Redis (best-effort)
        if self._connected and self._redis:
            try:
                key = f"{_CONV_PREFIX}{user_id}:{conversation_id}"
                await self._redis.delete(key)
                list_key = f"{_CONV_LIST_PREFIX}{user_id}"
                await self._redis.srem(list_key, conversation_id)
            except Exception as e:
                logger.warning("redis_delete_failed", error=str(e))

        # Hard delete from MySQL – ON DELETE CASCADE removes chat_messages automatically
        try:
            async with async_session_factory() as db:
                await db.execute(
                    delete(ConversationDB).where(
                        ConversationDB.id == conversation_id,
                        ConversationDB.user_id == user_id,
                    )
                )
                await db.commit()
            logger.info("conversation_deleted", user_id=user_id, conversation_id=conversation_id)
        except Exception as e:
            logger.warning("mysql_conv_delete_failed", error=str(e))

    async def append_message(
        self,
        user_id: str,
        conversation_id: str,
        message: ChatMessage,
    ) -> Conversation:
        """Append a message to a conversation, creating it if needed.
        Persists to both Redis (fast cache) and MySQL (durable storage).
        """
        conv = await self.get_conversation(user_id, conversation_id)
        if conv is None:
            conv = Conversation(id=conversation_id, title="New Chat")

        conv.messages.append(message)
        conv.updated_at = datetime.utcnow()

        # Auto-title from first user message
        if conv.title == "New Chat" and message.role == MessageRole.USER:
            words = message.content.strip().split()[:5]
            conv.title = " ".join(words) + ("..." if len(message.content.split()) > 5 else "")

        await self.save_conversation(user_id, conv)

        # Persist to MySQL
        try:
            await self._persist_message_to_db(user_id, conversation_id, conv.title, message)
        except Exception as e:
            logger.warning("mysql_chat_persist_failed", error=str(e))

        return conv

    async def _persist_message_to_db(
        self,
        user_id: str,
        conversation_id: str,
        title: str,
        message: ChatMessage,
    ) -> None:
        """Write a message to MySQL. Creates the conversation row if needed, then inserts the message."""
        metadata = {}
        if message.citations:
            metadata["citations"] = [c.model_dump() for c in message.citations]
        if message.confidence is not None:
            metadata["confidence"] = message.confidence

        async with async_session_factory() as db:
            # Upsert conversation row
            existing = await db.execute(
                select(ConversationDB).where(ConversationDB.id == conversation_id)
            )
            conv_row = existing.scalar_one_or_none()
            if conv_row is None:
                conv_row = ConversationDB(
                    id=conversation_id,
                    user_id=user_id,
                    title=title,
                )
                db.add(conv_row)
            else:
                # Update title and timestamp
                await db.execute(
                    update(ConversationDB)
                    .where(ConversationDB.id == conversation_id)
                    .values(title=title, updated_at=datetime.utcnow())
                )

            # Insert message
            msg_row = ChatMessageDB(
                conversation_id=conversation_id,
                role=message.role.value,
                content=message.content,
                metadata_json=json.dumps(metadata) if metadata else None,
            )
            db.add(msg_row)
            await db.commit()

    def get_recent_history(
        self,
        conversation: Conversation,
        max_messages: int | None = None,
    ) -> list[ChatMessage]:
        """Get recent chat history messages."""
        max_messages = max_messages or self._config.max_chat_history
        # Return the last N messages (user + assistant pairs)
        return conversation.messages[-(max_messages * 2):]

    # ── Query Cache ──

    async def get_cached_response(self, query_hash: str) -> str | None:
        """Check if a query result is cached."""
        if not self._connected or self._redis is None:
            return None
        try:
            key = f"{_CACHE_PREFIX}{query_hash}"
            return await self._redis.get(key)
        except Exception:
            return None

    async def cache_response(self, query_hash: str, response: str) -> None:
        """Cache a query response."""
        if not self._connected or self._redis is None:
            return
        try:
            key = f"{_CACHE_PREFIX}{query_hash}"
            await self._redis.set(key, response, ex=_CACHE_TTL)
        except Exception:
            pass

    async def invalidate_cache(self) -> int:
        """Invalidate all cached query responses (e.g. after document changes).
        Returns count of deleted keys."""
        if not self._connected or self._redis is None:
            return 0
        try:
            cursor = 0
            deleted = 0
            while True:
                cursor, keys = await self._redis.scan(cursor, match=f"{_CACHE_PREFIX}*", count=100)
                if keys:
                    deleted += await self._redis.delete(*keys)
                if cursor == 0:
                    break
            logger.info("cache_invalidated", deleted_keys=deleted)
            return deleted
        except Exception as e:
            logger.warning("cache_invalidation_failed", error=str(e))
            return 0

    # ── Health ──

    async def health_check(self) -> bool:
        try:
            await self._redis.ping()
            return True
        except Exception:
            return False

    async def close(self) -> None:
        if self._redis:
            await self._redis.close()
