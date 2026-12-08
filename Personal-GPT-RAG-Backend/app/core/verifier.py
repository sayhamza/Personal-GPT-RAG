"""
Stage 5: Verification (Self-Correction)
- Extract claims from the generated answer
- Verify each claim against source documents
- Compute confidence score
- Flag/remove unsupported claims
"""

from __future__ import annotations

import json
from typing import Sequence

from app.config import Settings
from app.core.generator import GenerationResult
from app.models.schemas import Citation, DocumentChunk
from app.services.ml.llm_service import LLMService

import structlog

logger = structlog.get_logger(__name__)


class Verifier:
    """Self-correction module that validates generated answers against sources."""

    def __init__(self, config: Settings, llm_service: LLMService):
        self._config = config
        self._llm = llm_service

    async def verify(
        self,
        query: str,
        generation_result: GenerationResult,
    ) -> VerificationResult:
        """
        1. Extract individual claims from the answer
        2. Check each claim against source documents
        3. Compute overall confidence
        4. Return corrected answer if needed
        """
        answer = generation_result.answer
        chunks = generation_result.source_chunks

        # Step 1: Extract claims
        claims = await self._extract_claims(answer)

        if not claims:
            return VerificationResult(
                original_answer=answer,
                verified_answer=answer,
                confidence=0.5,
                claims=claims,
                supported_claims=[],
                unsupported_claims=[],
                citations=generation_result.citations,
            )

        # Step 2: Verify each claim
        supported = []
        unsupported = []

        for claim in claims:
            is_supported = await self._verify_claim(claim, chunks)
            if is_supported:
                supported.append(claim)
            else:
                unsupported.append(claim)

        # Step 3: Compute confidence
        total = len(claims)
        confidence = len(supported) / total if total > 0 else 0.0

        logger.info(
            "verification_complete",
            total_claims=total,
            supported=len(supported),
            unsupported=len(unsupported),
            confidence=round(confidence, 3),
        )

        # Step 4: Decide response
        if confidence < self._config.confidence_threshold:
            # Too many unsupported claims – regenerate with correction
            verified_answer = await self._generate_corrected_answer(
                query, answer, unsupported, chunks
            )
            # Re-extract citations from corrected answer
            citations = generation_result.citations  # Keep existing for now
        else:
            verified_answer = answer
            citations = generation_result.citations

        return VerificationResult(
            original_answer=answer,
            verified_answer=verified_answer,
            confidence=confidence,
            claims=claims,
            supported_claims=supported,
            unsupported_claims=unsupported,
            citations=citations,
        )

    async def _extract_claims(self, answer: str) -> list[str]:
        """Extract individual factual claims from the answer."""
        system = (
            "Extract all factual claims from the following text. "
            "A claim is a statement that asserts something as true. "
            "Ignore meta-statements like 'According to the sources...' "
            "Return ONLY a JSON array of strings. Example: [\"claim1\", \"claim2\"]"
        )
        response = await self._llm.generate(system, answer, temperature=0.0, max_tokens=1000)

        try:
            cleaned = response.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.split("\n", 1)[1].rsplit("```", 1)[0]
            claims = json.loads(cleaned)
            if isinstance(claims, list) and all(isinstance(c, str) for c in claims):
                return claims
        except (json.JSONDecodeError, IndexError):
            pass

        return []

    async def _verify_claim(self, claim: str, chunks: Sequence[DocumentChunk]) -> bool:
        """Check if a claim is supported by the source documents."""
        # Combine source texts
        sources_text = "\n---\n".join(
            f"[{c.metadata.book_title}, p.{c.metadata.page_number}]: {c.text}"
            for c in chunks
        )

        system = (
            "You are a fact-checker. Determine if the following CLAIM is supported "
            "by the SOURCE DOCUMENTS provided. A claim is 'supported' if the documents "
            "contain information that directly states or logically implies the claim.\n\n"
            "Respond with ONLY 'SUPPORTED' or 'NOT_SUPPORTED'."
        )
        user = f"CLAIM: {claim}\n\nSOURCE DOCUMENTS:\n{sources_text}"

        response = await self._llm.generate(system, user, temperature=0.0, max_tokens=20)
        return "SUPPORTED" in response.upper()

    async def _generate_corrected_answer(
        self,
        query: str,
        original_answer: str,
        unsupported_claims: list[str],
        chunks: Sequence[DocumentChunk],
    ) -> str:
        """Generate a corrected answer that removes unsupported claims."""
        sources_text = "\n---\n".join(
            f"[{c.metadata.book_title}, p.{c.metadata.page_number}]: {c.text}"
            for c in chunks
        )

        unsupported_text = "\n".join(f"- {c}" for c in unsupported_claims)

        system = (
            "You are a careful Islamic scholar assistant. The previous answer contained "
            "claims that are NOT supported by the source documents. "
            "Rewrite the answer, REMOVING all unsupported claims. "
            "Only include information that is directly supported by the sources. "
            "Cite every claim with [Book: \"title\", Page: N]. "
            "If very little remains, say: 'I could not find a reliable answer in the available sources.'"
        )
        user = (
            f"QUESTION: {query}\n\n"
            f"PREVIOUS ANSWER:\n{original_answer}\n\n"
            f"UNSUPPORTED CLAIMS:\n{unsupported_text}\n\n"
            f"SOURCE DOCUMENTS:\n{sources_text}"
        )

        return await self._llm.generate(system, user, temperature=0.1, max_tokens=2048)


class VerificationResult:
    """Result of the verification stage."""

    def __init__(
        self,
        original_answer: str,
        verified_answer: str,
        confidence: float,
        claims: list[str],
        supported_claims: list[str],
        unsupported_claims: list[str],
        citations: list[Citation],
    ):
        self.original_answer = original_answer
        self.verified_answer = verified_answer
        self.confidence = confidence
        self.claims = claims
        self.supported_claims = supported_claims
        self.unsupported_claims = unsupported_claims
        self.citations = citations
