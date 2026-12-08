"""
Chat API – query endpoint and WebSocket streaming.
"""

from __future__ import annotations

import time
import uuid

import asyncio
from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect, status

from app.auth import get_verified_user, authenticate_websocket
from app.core.rag_graph import RAGGraph
from app.dependencies import get_rag_graph, get_session_service
from app.middleware.metrics import ACTIVE_WEBSOCKETS
from app.models.db_models import User
from app.models.schemas import (
    QueryRequest,
    QueryResponse,
    WSIncoming,
    WSOutgoing,
)
from app.services.stores.session_service import SessionService

import structlog

logger = structlog.get_logger(__name__)

router = APIRouter(tags=["chat"])


@router.post(
    "/query",
    response_model=QueryResponse,
    summary="Execute RAG query",
    description="Performs hybrid search across vector + graph stores, re-ranks results, and generates a cited answer.",
    responses={
        401: {"description": "Not authenticated or token expired"},
        403: {"description": "Email not verified"},
        429: {"description": "Rate limit exceeded"},
        503: {"description": "LLM service unavailable (circuit breaker open)"},
    },
)
async def query(
    request: QueryRequest,
    graph: RAGGraph = Depends(get_rag_graph),
    current_user: User = Depends(get_verified_user),
):
    """Non-streaming RAG query endpoint."""
    conversation_id = request.conversation_id or str(uuid.uuid4())

    response = await graph.query(
        question=request.question,
        conversation_id=conversation_id,
        user_id=str(current_user.id),
    )
    response.conversation_id = conversation_id
    return response


@router.websocket("/ws/chat")
async def websocket_chat(
    websocket: WebSocket,
    graph: RAGGraph = Depends(get_rag_graph),
    session_service: SessionService = Depends(get_session_service),
):
    """
    WebSocket endpoint for streaming chat.
    Authenticates via access_token cookie — no session_id in URL.

    Client sends: {"type": "query", "question": "...", "conversation_id": "..."}
    Server sends: {"type": "token|citations|reasoning|done|error", ...}
    """
    # Authenticate before accepting
    user = await authenticate_websocket(websocket)
    if not user:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await websocket.accept()
    user_id = str(user.id)
    ACTIVE_WEBSOCKETS.inc()
    logger.info("ws_connected", user_id=user_id)

    # Per-connection message rate limiter (max 10 messages per 60s)
    _ws_timestamps: list[float] = []
    _WS_MAX_MSG = 10
    _WS_WINDOW = 60.0
    # Idle timeout: close connection after 30 minutes of no messages
    _WS_IDLE_TIMEOUT = 1800.0  # 30 minutes

    try:
        while True:
            # Receive message with idle timeout
            try:
                raw = await asyncio.wait_for(
                    websocket.receive_text(), timeout=_WS_IDLE_TIMEOUT
                )
            except asyncio.TimeoutError:
                logger.info("ws_idle_timeout", user_id=user_id)
                await websocket.send_text(
                    WSOutgoing(type="error", content="Connection closed due to inactivity.").model_dump_json()
                )
                await websocket.close(code=1000)
                return

            # Rate limit WebSocket messages
            now = time.time()
            _ws_timestamps = [t for t in _ws_timestamps if t > now - _WS_WINDOW]
            if len(_ws_timestamps) >= _WS_MAX_MSG:
                await websocket.send_text(
                    WSOutgoing(type="error", content="Too many messages. Please slow down.").model_dump_json()
                )
                continue
            _ws_timestamps.append(now)

            try:
                incoming = WSIncoming.model_validate_json(raw)
            except Exception as e:
                await websocket.send_text(
                    WSOutgoing(type="error", content=f"Invalid message: {e}").model_dump_json()
                )
                continue

            if incoming.type == "stop":
                continue  # Client requested stop – future: implement cancellation

            if not incoming.question.strip():
                await websocket.send_text(
                    WSOutgoing(type="error", content="Empty question").model_dump_json()
                )
                continue

            conversation_id = incoming.conversation_id or str(uuid.uuid4())

            try:
                async for event in graph.query_stream(
                    question=incoming.question,
                    conversation_id=conversation_id,
                    user_id=user_id,
                ):
                    msg = WSOutgoing(
                        type=event.get("type", "token"),
                        content=event.get("content", ""),
                        citations=event.get("citations", []),
                        confidence=event.get("confidence"),
                        conversation_id=conversation_id,
                    )
                    await websocket.send_text(msg.model_dump_json())

            except Exception as e:
                import traceback
                tb = traceback.format_exc()
                logger.error("ws_pipeline_error", error=str(e), traceback=tb)
                await websocket.send_text(
                    WSOutgoing(
                        type="error",
                        content=f"An error occurred: {str(e)[:200]}",
                        conversation_id=conversation_id,
                    ).model_dump_json()
                )

    except WebSocketDisconnect:
        logger.info("ws_disconnected", user_id=user_id)
    except Exception as e:
        logger.error("ws_unexpected_error", error=str(e))
    finally:
        ACTIVE_WEBSOCKETS.dec()
