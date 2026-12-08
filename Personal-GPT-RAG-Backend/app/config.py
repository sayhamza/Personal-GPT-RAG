"""
Application configuration – loaded from environment variables via pydantic-settings.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=os.getenv("ENV_FILE", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── OpenAI / APIM Gateway ──
    openai_api_key: str = ""
    openai_model: str = "gpt-4o"
    openai_fallback_model: str = "gpt-4o-mini"
    openai_embedding_model: str = ""  # empty → use local model
    openai_base_url: str = ""  # custom base URL (e.g. APIM gateway)
    openai_subscription_key: str = ""  # Ocp-Apim-Subscription-Key header

    # ── Azure OpenAI (set azure_openai_api_key to enable) ──
    azure_openai_api_key: str = ""
    azure_openai_endpoint: str = ""
    azure_openai_api_version: str = "2025-01-01-preview"
    azure_openai_deployment: str = ""
    azure_openai_model_name: str = ""

    # ── Google Gemini (set google_api_key to enable) ──
    google_api_key: str = ""
    google_model: str = "gemini-2.5-flash"

    @property
    def use_azure(self) -> bool:
        return bool(self.azure_openai_api_key and self.azure_openai_endpoint)

    @property
    def use_google(self) -> bool:
        return bool(self.google_api_key) and not self.use_azure

    # ── Qdrant ──
    qdrant_host: str = "localhost"
    qdrant_port: int = 6333
    qdrant_collection: str = "qdrant_collection"

    # ── Neo4j ──
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = ""

    # ── Redis ──
    redis_url: str = "redis://localhost:6379/0"

    # ── Celery ──
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    # ── Embedding ──
    embedding_model_name: str = "intfloat/multilingual-e5-large"
    embedding_dimension: int = 1024

    # ── Re-ranker ──
    reranker_model_name: str = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"

    # ── Pipeline ──
    retrieval_top_k: int = 20
    rerank_top_k: int = 5
    chunk_size: int = 512
    chunk_overlap: int = 64
    confidence_threshold: float = 0.7
    max_chat_history: int = 5

    # ── CORS ──
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # ── Upload ──
    upload_dir: str = "../data/uploads"
    max_upload_size_mb: int = 100

    # ── Google Drive ──
    gdrive_credentials_path: str = ""
    gdrive_folder_id: str = ""

    # ── Auth / Security ──
    jwt_secret_key: str = ""
    jwt_access_expire_minutes: int = 30
    jwt_refresh_expire_days: int = 7
    cookie_secure: bool = True
    cookie_samesite: str = "lax"  # "lax" for local dev; "none" required for cross-origin (GitHub Pages → API)
    cookie_domain: str = ""  # e.g. "api.yourdomain.com" in prod; required when SameSite=None
    rate_limit_per_minute: int = 60
    allow_registration: bool = True  # disable in prod if needed

    # ── Email (SMTP) ──
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from_email: str = ""
    smtp_from_name: str = "Personal-GPT"
    smtp_use_tls: bool = True
    otp_expire_minutes: int = 10

    # ── Google OAuth ──
    google_oauth_client_id: str = ""

    # ── MySQL Database ──
    mysql_host: str = "localhost"
    mysql_port: int = 3306
    mysql_user: str = "root"
    mysql_password: str = ""
    mysql_database: str = "personal_gpt"
    mysql_pool_size: int = 10
    mysql_max_overflow: int = 20
    mysql_pool_recycle: int = 3600  # seconds before connection recycle

    @property
    def database_url(self) -> str:
        return (
            f"mysql+aiomysql://{self.mysql_user}:{self.mysql_password}"
            f"@{self.mysql_host}:{self.mysql_port}/{self.mysql_database}"
            f"?charset=utf8mb4"
        )

    # ── Environment ──
    environment: str = "development"  # "development" | "staging" | "production"

    # ── Logging ──
    log_level: str = "INFO"
    log_format: str = "console"  # "console" or "json"

    @model_validator(mode="after")
    def _validate_required_secrets(self) -> "Settings":
        """Fail fast if critical secrets are missing."""
        errors: list[str] = []
        if not self.jwt_secret_key:
            errors.append("JWT_SECRET_KEY is required")
        if self.jwt_secret_key == "CHANGE-ME-IN-PRODUCTION-use-openssl-rand-hex-32":
            errors.append("JWT_SECRET_KEY must be changed from the placeholder")
        if not self.mysql_password:
            errors.append("MYSQL_PASSWORD is required")

        # At least one LLM provider must be configured
        has_llm = (
            self.openai_api_key
            or self.azure_openai_api_key
            or self.google_api_key
            or (self.openai_subscription_key and self.openai_base_url)
        )
        if not has_llm:
            errors.append(
                "No LLM provider configured. Set one of: "
                "OPENAI_API_KEY, AZURE_OPENAI_API_KEY, GOOGLE_API_KEY, "
                "or OPENAI_SUBSCRIPTION_KEY + OPENAI_BASE_URL"
            )

        if self.environment == "production":
            if not self.cookie_secure:
                errors.append("COOKIE_SECURE must be True in production")
            if not self.neo4j_password:
                errors.append("NEO4J_PASSWORD is required in production")

        if errors:
            raise ValueError(
                "Configuration errors:\n" + "\n".join(f"  - {e}" for e in errors)
            )
        return self

    @property
    def upload_path(self) -> Path:
        p = Path(self.upload_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p


@lru_cache()
def get_settings() -> Settings:
    return Settings()
