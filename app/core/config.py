"""Environment-driven application configuration using Pydantic v2 Settings."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized typed configuration for backend and services."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "AI Customer Support Agent"
    app_env: str = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    secret_key: str = Field(
        default="dev-only-insecure-secret-key-change-in-production-32bytes",
        min_length=16,
    )
    access_token_expire_minutes: int = Field(default=480, ge=5, le=10080)
    cors_origins: str = "http://localhost:8501,http://127.0.0.1:8501"

    # Database
    database_url: str = "sqlite:///./data/support_agent.db"

    # OpenAI
    openai_api_key: str = ""
    openai_chat_model: str = "gpt-4o-mini"
    openai_embedding_model: str = "text-embedding-3-small"
    openai_timeout_seconds: int = Field(default=30, ge=5, le=120)
    openai_max_retries: int = Field(default=2, ge=0, le=5)

    # ChromaDB & RAG
    chroma_persist_directory: str = "./data/chroma_db"
    chroma_collection_name: str = "support_knowledge_base"
    rag_top_k: int = Field(default=4, ge=1, le=20)
    rag_min_relevance_score: float = Field(default=0.35, ge=0.0, le=1.0)
    chunk_size: int = Field(default=750, ge=150, le=4000)
    chunk_overlap: int = Field(default=150, ge=0, le=1000)

    # Escalation thresholds
    escalation_confidence_threshold: float = Field(default=0.70, ge=0.1, le=0.99)
    escalation_low_knowledge_threshold: float = Field(default=0.38, ge=0.05, le=0.95)
    escalation_negative_sentiment_priority_trigger: bool = True

    # Security & Upload limits
    max_upload_size_mb: int = Field(default=10, ge=1, le=100)
    rate_limit_requests_per_minute: int = Field(default=120, ge=10, le=10000)
    auth_rate_limit_requests_per_minute: int = Field(default=30, ge=5, le=1000)
    allow_public_ticket_submission: bool = True
    rate_limit_enabled: bool = True

    # Seed defaults
    seed_default_admin_email: str = "admin@supportai.example"
    seed_default_admin_password: str = "ChangeMeAdmin!2026"
    seed_default_agent_email: str = "agent@supportai.example"
    seed_default_agent_password: str = "ChangeMeAgent!2026"

    # Paths
    sample_documents_dir: str = "./data/documents"
    uploads_dir: str = "./data/uploads"

    @field_validator("chunk_overlap")
    @classmethod
    def validate_chunk_overlap(cls, v: int, info) -> int:
        chunk_size = info.data.get("chunk_size", 750)
        if v >= chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")
        return v

    @property
    def openai_enabled(self) -> bool:
        key = (self.openai_api_key or "").strip()
        return bool(key) and not key.startswith("your-") and len(key) > 10

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    def ensure_directories(self) -> None:
        if self.is_sqlite and self.database_url != "sqlite:///:memory:":
            raw_path = self.database_url.replace("sqlite:///", "", 1)
            if raw_path and raw_path != ":memory:":
                Path(raw_path).parent.mkdir(parents=True, exist_ok=True)
        Path(self.chroma_persist_directory).mkdir(parents=True, exist_ok=True)
        Path(self.uploads_dir).mkdir(parents=True, exist_ok=True)
        Path(self.sample_documents_dir).mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    settings = Settings()
    settings.ensure_directories()
    return settings
