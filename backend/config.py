"""
Dynamic GraphRAG — Application Configuration

Loads all configuration from environment variables using Pydantic Settings.
Every external service, feature toggle, and tuning parameter is defined here.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central configuration loaded from environment variables / .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── LLM ──────────────────────────────────────────────────
    llm_provider: Literal["gemini", "openai", "groq"] = "gemini"
    llm_model: str = "gemini-3.7-flash"
    llm_api_key: str = ""
    llm_temperature: float = Field(default=0.1, ge=0.0, le=2.0)
    llm_max_tokens: int = Field(default=4096, ge=1)

    # ── Embeddings ───────────────────────────────────────────
    # "hashing" is a deterministic offline provider used for tests and
    # when no embedding API key is configured.
    embedding_provider: Literal["gemini", "openai", "hashing"] = "gemini"
    embedding_model: str = "text-embedding-004"
    embedding_api_key: str = ""

    # ── Neo4j ────────────────────────────────────────────────
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = "changeme"
    neo4j_database: str = "neo4j"

    # ── ChromaDB ─────────────────────────────────────────────
    chroma_persist_dir: str = "./chroma_data"
    chroma_collection_chunks: str = "document_chunks"
    chroma_collection_entities: str = "entity_descriptions"

    # ── Ingestion ────────────────────────────────────────────
    chunk_size: int = Field(default=1000, ge=100)
    chunk_overlap: int = Field(default=200, ge=0)
    max_file_size_mb: int = Field(default=50, ge=1)

    # ── Retrieval ────────────────────────────────────────────
    default_top_k: int = Field(default=5, ge=1)
    default_k_hops: int = Field(default=2, ge=1, le=5)
    retrieval_mode: Literal["vector", "graph", "hybrid"] = "hybrid"

    # ── Application ──────────────────────────────────────────
    app_host: str = "0.0.0.0"
    app_port: int = Field(default=8000, ge=1, le=65535)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    cors_origins: list[str] = Field(default=["http://localhost:8501", "http://localhost:5173"])

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, v: str | list[str]) -> list[str]:
        """Accept CORS origins as a JSON string or a Python list."""
        if isinstance(v, str):
            try:
                parsed = json.loads(v)
                if isinstance(parsed, list):
                    return parsed
            except (json.JSONDecodeError, TypeError):
                pass
            # Treat as a single-origin string
            return [v]
        return v

    @property
    def max_file_size_bytes(self) -> int:
        """Maximum upload file size in bytes."""
        return self.max_file_size_mb * 1024 * 1024

    @property
    def chroma_persist_path(self) -> Path:
        """Resolved ChromaDB persistence directory."""
        return Path(self.chroma_persist_dir).resolve()


def get_settings() -> Settings:
    """Create and return a Settings instance.

    Uses lru_cache-like behaviour at the call site (FastAPI Depends)
    so the .env file is read only once per process.
    """
    return Settings()
