"""
Conversations API – list, get, delete conversations, and feedback.
All data is scoped to the authenticated user (user_id).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_verified_user
from app.database import get_db
from app.dependencies import get_session_service
from app.models.db_models import User, Feedback as FeedbackDB, ChatMessage as ChatMessageDB, Conversation as ConversationDB
from app.models.schemas import Conversation, ConversationListItem, FeedbackRequest, FeedbackResponse
from app.services.stores.session_service import SessionService

router = APIRouter(tags=["conversations"])


@router.get("/conversations", response_model=list[ConversationListItem])
async def list_conversations(
    session_service: SessionService = Depends(get_session_service),
    current_user: User = Depends(get_verified_user),
):
    """List all conversations for the current user (lightweight — no full messages)."""
    user_id = str(current_user.id)
    return await session_service.list_conversation_summaries(user_id)


@router.get("/conversations/{conversation_id}", response_model=Conversation)
async def get_conversation(
    conversation_id: str,
    session_service: SessionService = Depends(get_session_service),
    current_user: User = Depends(get_verified_user),
):
    """Get a conversation with full message history."""
    user_id = str(current_user.id)
    conv = await session_service.get_conversation(user_id, conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conv


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(
    conversation_id: str,
    session_service: SessionService = Depends(get_session_service),
    current_user: User = Depends(get_verified_user),
):
    """Delete a conversation for the current user."""
    user_id = str(current_user.id)
    await session_service.delete_conversation(user_id, conversation_id)
    return {"status": "deleted"}


@router.post("/feedback", response_model=FeedbackResponse)
async def submit_feedback(
    body: FeedbackRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_verified_user),
):
    """Submit thumbs up/down feedback on an assistant message."""
    user_id = str(current_user.id)

    # Verify the conversation belongs to the user
    conv = await db.execute(
        select(ConversationDB).where(
            ConversationDB.id == body.conversation_id,
            ConversationDB.user_id == user_id,
        )
    )
    if not conv.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Conversation not found")

    # Verify the message exists in that conversation
    msg = await db.execute(
        select(ChatMessageDB).where(
            ChatMessageDB.id == body.message_id,
            ChatMessageDB.conversation_id == body.conversation_id,
        )
    )
    if not msg.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Message not found")

    # Upsert: one feedback per user per message
    existing = await db.execute(
        select(FeedbackDB).where(
            FeedbackDB.user_id == user_id,
            FeedbackDB.message_id == body.message_id,
        )
    )
    fb = existing.scalar_one_or_none()
    if fb:
        fb.rating = body.rating
        fb.comment = body.comment
    else:
        fb = FeedbackDB(
            user_id=user_id,
            conversation_id=body.conversation_id,
            message_id=body.message_id,
            rating=body.rating,
            comment=body.comment,
        )
        db.add(fb)

    await db.commit()
    await db.refresh(fb)
    return FeedbackResponse(id=fb.id, rating=fb.rating, created_at=fb.created_at)
