"""
LLM service – OpenAI GPT-4o with fallback, streaming, circuit breaker,
and structured outputs.
"""

from __future__ import annotations

from typing import AsyncGenerator

import httpx
import openai
import pybreaker
from tenacity import retry, stop_after_attempt, wait_exponential

from app.config import Settings
from app.models.schemas import ChatMessage

import structlog

logger = structlog.get_logger(__name__)


class _CircuitBreakerListener(pybreaker.CircuitBreakerListener):
    """Logs and reports metrics on circuit breaker state changes."""

    def state_change(self, cb, old_state, new_state):
        logger.warning(
            "circuit_breaker_state_change",
            breaker=cb.name,
            old_state=str(old_state),
            new_state=str(new_state),
        )
        try:
            from app.middleware.metrics import CIRCUIT_BREAKER_STATE
            CIRCUIT_BREAKER_STATE.labels(service=cb.name).state(str(new_state))
        except Exception:
            pass

    def failure(self, cb, exc):
        logger.warning("circuit_breaker_failure", breaker=cb.name, error=str(exc))

    def success(self, cb):
        pass


# Circuit breaker: opens after 5 consecutive failures, resets after 30s
_llm_breaker = pybreaker.CircuitBreaker(
    fail_max=5,
    reset_timeout=30,
    name="llm_service",
    exclude=[openai.RateLimitError],  # rate limits use fallback, not circuit breaker
    listeners=[_CircuitBreakerListener()],
)


class _APIMAuth(httpx.Auth):
    """Custom httpx auth that replaces Bearer token with APIM subscription key."""

    def __init__(self, subscription_key: str):
        self._key = subscription_key

    def auth_flow(self, request):
        request.headers.pop("authorization", None)
        request.headers.pop("Authorization", None)
        request.headers["Ocp-Apim-Subscription-Key"] = self._key
        yield request


class LLMService:
    """Handles all LLM interactions with OpenAI, Azure OpenAI, or Google Gemini."""

    def __init__(self, config: Settings):
        self._config = config

        if config.use_azure:
            self._client = openai.AsyncAzureOpenAI(
                api_key=config.azure_openai_api_key,
                azure_endpoint=config.azure_openai_endpoint,
                api_version=config.azure_openai_api_version,
            )
            self._model = config.azure_openai_deployment or config.azure_openai_model_name
            self._fallback_model = self._model
            logger.info("llm_service_init", provider="azure", model=self._model)
        elif config.use_google:
            self._client = openai.AsyncOpenAI(
                api_key=config.google_api_key,
                base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
            )
            self._model = config.google_model
            self._fallback_model = self._model
            logger.info("llm_service_init", provider="google", model=self._model)
        elif config.openai_subscription_key and config.openai_base_url:
            # APIM gateway (e.g. Deloitte GenAI Center)
            http_client = httpx.AsyncClient(
                auth=_APIMAuth(config.openai_subscription_key),
            )
            self._client = openai.AsyncOpenAI(
                base_url=config.openai_base_url,
                api_key="apim",
                http_client=http_client,
            )
            self._model = config.openai_model
            self._fallback_model = config.openai_fallback_model
            logger.info("llm_service_init", provider="apim", model=self._model,
                        base_url=config.openai_base_url)
        else:
            self._client = openai.AsyncOpenAI(api_key=config.openai_api_key)
            self._model = config.openai_model
            self._fallback_model = config.openai_fallback_model
            logger.info("llm_service_init", provider="openai", model=self._model)

    @_llm_breaker
    @retry(stop=stop_after_attempt(2), wait=wait_exponential(min=1, max=5))
    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        chat_history: list[ChatMessage] | None = None,
        temperature: float = 0.1,
        max_tokens: int = 2048,
    ) -> str:
        """Generate a non-streaming response."""
        messages = self._build_messages(system_prompt, user_prompt, chat_history)

        try:
            response = await self._client.chat.completions.create(
                model=self._model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                timeout=60,
            )
            return response.choices[0].message.content or ""
        except openai.RateLimitError:
            logger.warning("rate_limit_hit, falling back", model=self._fallback_model)
            response = await self._client.chat.completions.create(
                model=self._fallback_model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                timeout=60,
            )
            return response.choices[0].message.content or ""

    @_llm_breaker
    @retry(stop=stop_after_attempt(2), wait=wait_exponential(min=1, max=3))
    async def generate_stream(
        self,
        system_prompt: str,
        user_prompt: str,
        chat_history: list[ChatMessage] | None = None,
        temperature: float = 0.1,
        max_tokens: int = 2048,
    ) -> AsyncGenerator[str, None]:
        """Generate a streaming response, yielding tokens."""
        messages = self._build_messages(system_prompt, user_prompt, chat_history)

        try:
            stream = await self._client.chat.completions.create(
                model=self._model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                stream=True,
            )

            async for chunk in stream:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                if delta.content:
                    yield delta.content

        except openai.RateLimitError:
            logger.warning("stream_rate_limit, falling back")
            stream = await self._client.chat.completions.create(
                model=self._fallback_model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                stream=True,
            )
            async for chunk in stream:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                if delta.content:
                    yield delta.content

    def _build_messages(
        self,
        system_prompt: str,
        user_prompt: str,
        chat_history: list[ChatMessage] | None = None,
    ) -> list[dict]:
        """Build the messages array for OpenAI API."""
        messages = [{"role": "system", "content": system_prompt}]

        if chat_history:
            for msg in chat_history:
                messages.append({
                    "role": msg.role.value,
                    "content": msg.content,
                })

        messages.append({"role": "user", "content": user_prompt})
        return messages

    async def decompose_query(self, query: str) -> list[str]:
        """Break a complex query into sub-questions using LLM."""
        system = (
            "You are a query decomposition expert. Given a user's question, "
            "break it down into 1-4 simpler sub-questions that together would "
            "answer the original question. If the question is already simple, "
            "return just the original question.\n"
            "Return ONLY a JSON array of strings. Example: [\"sub-q1\", \"sub-q2\"]"
        )
        response = await self.generate(system, query, temperature=0.0, max_tokens=500)

        # Parse the JSON array
        import json
        try:
            # Strip markdown code block if present
            cleaned = response.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.split("\n", 1)[1].rsplit("```", 1)[0]
            sub_questions = json.loads(cleaned)
            if isinstance(sub_questions, list) and all(isinstance(q, str) for q in sub_questions):
                return sub_questions
        except (json.JSONDecodeError, IndexError):
            pass

        return [query]  # Fallback: use original query

    async def compress_context(self, text: str, query: str) -> str:
        """Compress a long context passage to its most relevant parts."""
        system = (
            "You are a context compressor. Given a query and a long text passage, "
            "extract and return ONLY the sentences/paragraphs that are directly relevant "
            "to answering the query. Preserve exact wording – do NOT paraphrase or add information. "
            "If nothing is relevant, return 'NOT_RELEVANT'."
        )
        user = f"Query: {query}\n\nText:\n{text}"
        return await self.generate(system, user, temperature=0.0, max_tokens=1000)

    async def summarize_chat_history(self, messages: list[ChatMessage]) -> str:
        """Summarize older chat history into a condensed context block."""
        if not messages:
            return ""

        history_text = "\n".join(
            f"{msg.role.value}: {msg.content}" for msg in messages
        )
        system = (
            "Summarize the following conversation in 2-3 sentences, preserving "
            "the key topics discussed and any important context for future questions."
        )
        return await self.generate(system, history_text, temperature=0.0, max_tokens=300)
