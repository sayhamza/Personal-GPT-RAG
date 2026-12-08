"""
Stage 4: Generation
- Chain-of-Thought reasoning
- Citation enforcement (every claim → [Book, Page])
- Chat history context window management
- Streaming support
"""

from __future__ import annotations

from typing import AsyncGenerator, Sequence

from app.config import Settings
from app.models.schemas import ChatMessage, Citation, DocumentChunk, Language, MessageRole
from app.services.ml.llm_service import LLMService
from app.services.stores.session_service import SessionService

import structlog

logger = structlog.get_logger(__name__)

# ── System Prompt Template ──

_SYSTEM_PROMPT = """You are a knowledgeable RAG personal assistant specializing in the texts of multiple languages. You answer questions ONLY based on the provided source documents.

CRITICAL RULES:
1. ONLY use information from the provided SOURCE DOCUMENTS below. Never use outside knowledge.
2. For EVERY factual claim, cite the source using this exact format: [Book: "title", Page: N]
3. If the sources don't contain enough information to answer, say: "I could not find a reliable answer in the available sources."
4. Think step-by-step internally before answering, but do NOT show your reasoning process to the user.
5. If the question is in Urdu, Hindi, or Roman Urdu, respond in the SAME LANGUAGE as the question.
6. Preserve religious terms and proper nouns in their original form.

RESPONSE FORMAT:
- Provide your detailed answer directly with inline citations.
- End with a **Sources:** section listing all cited sources.
- Do NOT include any "Reasoning:" or "thinking" sections in your response.

{context_section}

{history_section}"""

_CONTEXT_TEMPLATE = """SOURCE DOCUMENTS:
{sources}"""

_HISTORY_TEMPLATE = """PREVIOUS CONVERSATION CONTEXT:
{history}"""

_DIRECT_SYSTEM_PROMPT = """You are a knowledgeable RAG personal assistant specializing in the texts of multiple languages. The knowledge base is currently unavailable, so answer from your general knowledge.

RULES:
1. Answer the user's question helpfully and accurately.
2. If the question is about specific texts, note that the knowledge base is offline and your answer is from general knowledge.
3. If the question is in Urdu, Hindi, or Roman Urdu, respond in the SAME LANGUAGE as the question.
4. Preserve religious terms and proper nouns in their original form.

{history_section}"""


class Generator:
    """Generates answers with chain-of-thought reasoning and citation enforcement."""

    def __init__(
        self,
        config: Settings,
        llm_service: LLMService,
        session_service: SessionService,
    ):
        self._config = config
        self._llm = llm_service
        self._session = session_service

    async def generate(
        self,
        query: str,
        chunks: Sequence[DocumentChunk],
        conversation_id: str | None = None,
        user_id: str | None = None,
        language: Language = Language.ENGLISH,
    ) -> GenerationResult:
        """Generate a non-streaming answer."""
        system_prompt = await self._build_system_prompt(
            chunks, conversation_id, user_id
        )

        response = await self._llm.generate(
            system_prompt=system_prompt,
            user_prompt=query,
            temperature=0.1,
            max_tokens=2048,
        )

        citations = self._extract_citations(response, chunks)

        return GenerationResult(
            answer=response,
            citations=citations,
            source_chunks=list(chunks),
        )

    async def generate_stream(
        self,
        query: str,
        chunks: Sequence[DocumentChunk],
        conversation_id: str | None = None,
        user_id: str | None = None,
        language: Language = Language.ENGLISH,
    ) -> AsyncGenerator[str, None]:
        """Generate a streaming answer, yielding tokens."""
        system_prompt = await self._build_system_prompt(
            chunks, conversation_id, user_id
        )

        async for token in self._llm.generate_stream(
            system_prompt=system_prompt,
            user_prompt=query,
            temperature=0.1,
            max_tokens=2048,
        ):
            yield token

    async def _build_system_prompt(
        self,
        chunks: Sequence[DocumentChunk],
        conversation_id: str | None,
        user_id: str | None,
    ) -> str:
        """Build the full system prompt with context and history."""
        # Format source documents
        sources_text = ""
        for i, chunk in enumerate(chunks, 1):
            meta = chunk.metadata
            source_label = f'[Source {i}: Book: "{meta.book_title}", Page: {meta.page_number}]'
            sources_text += f"\n{source_label}\n{chunk.text}\n"

        context_section = _CONTEXT_TEMPLATE.format(sources=sources_text) if sources_text else ""

        # Build chat history context
        history_section = ""
        if conversation_id and user_id:
            try:
                conv = await self._session.get_conversation(user_id, conversation_id)
            except Exception:
                conv = None
            if conv and conv.messages:
                recent = self._session.get_recent_history(conv)
                older = conv.messages[: -len(recent)] if len(conv.messages) > len(recent) else []

                history_parts = []
                # Summarize older messages if they exist
                if older:
                    summary = await self._llm.summarize_chat_history(older)
                    if summary:
                        history_parts.append(f"[Previous context summary]: {summary}")

                # Add recent messages verbatim
                for msg in recent:
                    role = "User" if msg.role == MessageRole.USER else "Assistant"
                    history_parts.append(f"{role}: {msg.content}")

                if history_parts:
                    history_section = _HISTORY_TEMPLATE.format(
                        history="\n".join(history_parts)
                    )

        return _SYSTEM_PROMPT.format(
            context_section=context_section,
            history_section=history_section,
        ) if chunks else _DIRECT_SYSTEM_PROMPT.format(
            history_section=history_section,
        )

    def _extract_citations(
        self,
        response: str,
        chunks: Sequence[DocumentChunk],
    ) -> list[Citation]:
        """Extract citations from the generated response and map to source chunks."""
        import re

        citations = []
        seen = set()

        # Match patterns like [Book: "title", Page: N]
        pattern = r'\[Book:\s*"([^"]+)",\s*Page:\s*(\d+)\]'
        matches = re.findall(pattern, response)

        for title, page in matches:
            key = f"{title}:{page}"
            if key in seen:
                continue
            seen.add(key)

            # Find the matching chunk
            chunk_id = ""
            snippet = ""
            for chunk in chunks:
                if (chunk.metadata.book_title == title and
                        str(chunk.metadata.page_number) == page):
                    chunk_id = chunk.id
                    snippet = chunk.text[:200]
                    break

            citations.append(Citation(
                book_title=title,
                page_number=int(page),
                chunk_id=chunk_id,
                text_snippet=snippet,
            ))

        return citations


class GenerationResult:
    """Result of the generation stage."""

    def __init__(
        self,
        answer: str,
        citations: list[Citation],
        source_chunks: list[DocumentChunk],
    ):
        self.answer = answer
        self.citations = citations
        self.source_chunks = source_chunks
