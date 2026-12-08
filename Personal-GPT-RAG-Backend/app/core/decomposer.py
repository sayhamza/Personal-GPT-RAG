"""
Stage 1: Query Decomposition
- Break complex questions into sub-questions
- Detect language
- Translate Roman Urdu / Urdu / Hindi queries to English for embedding
"""

from __future__ import annotations

from app.ingestion.language_detector import detect_language
from app.models.schemas import Language
from app.services.ml.llm_service import LLMService

import structlog

logger = structlog.get_logger(__name__)


class QueryDecomposer:
    """Decomposes complex user queries into sub-questions."""

    def __init__(self, llm_service: LLMService):
        self._llm = llm_service

    async def decompose(self, query: str) -> DecomposedQuery:
        """
        1. Detect language
        2. Break into sub-questions
        3. Generate English version for embedding (if non-English)
        """
        language = detect_language(query)
        logger.info("query_language_detected", language=language.value, query=query[:80])

        # Decompose into sub-questions
        sub_questions = await self._llm.decompose_query(query)
        logger.info("query_decomposed", sub_count=len(sub_questions))

        # Translate to English for embedding if needed
        english_query = query
        english_sub_questions = sub_questions

        if language in (Language.URDU, Language.HINDI, Language.ROMAN_URDU):
            english_query = await self._translate_to_english(query)
            english_sub_questions = []
            for sq in sub_questions:
                translated = await self._translate_to_english(sq)
                english_sub_questions.append(translated)

        return DecomposedQuery(
            original_query=query,
            language=language,
            sub_questions=sub_questions,
            english_query=english_query,
            english_sub_questions=english_sub_questions,
        )

    async def _translate_to_english(self, text: str) -> str:
        """Translate non-English text to English for better embedding matching."""
        system = (
            "You are a translator. Translate the following text to English. "
            "Preserve religious terms, proper nouns, and technical vocabulary. "
            "Return ONLY the translation, nothing else."
        )
        translated = await self._llm.generate(system, text, temperature=0.0, max_tokens=500)
        return translated.strip()


class DecomposedQuery:
    """Result of query decomposition."""

    def __init__(
        self,
        original_query: str,
        language: Language,
        sub_questions: list[str],
        english_query: str,
        english_sub_questions: list[str],
    ):
        self.original_query = original_query
        self.language = language
        self.sub_questions = sub_questions
        self.english_query = english_query
        self.english_sub_questions = english_sub_questions
