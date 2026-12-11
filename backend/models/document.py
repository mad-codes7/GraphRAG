"""
Dynamic GraphRAG — Document & Chunk Models

Core Pydantic models for representing documents and their chunks
throughout the ingestion pipeline.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator


class DocumentMetadata(BaseModel):
    """Tracks document ingestion status."""
    
    document_id: str
    filename: str
    status: str = "processing"  # processing, completed, failed, already_exists
    uploaded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    page_count: int = 0
    chunk_count: int = 0
    processed_chunks: int = 0
    reused_chunks: int = 0
    source_url: str | None = None
    entity_count: int = 0
    relationship_count: int = 0
    error_message: str | None = None

class Document(BaseModel):
    """Represents a raw document ingested into the system."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    filename: str
    file_type: str = Field(default="", validate_default=True) # txt, md, pdf
    content: str = ""                       # full raw text
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @field_validator("filename")
    @classmethod
    def filename_not_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("filename must not be empty")
        return v

    @field_validator("file_type", mode="before")
    @classmethod
    def infer_file_type(cls, v: str, info) -> str:
        """If file_type is empty, infer from filename extension."""
        if v:
            return v.lower().lstrip(".")
        filename = info.data.get("filename", "")
        if not filename:
            return "txt"
        if "." in filename:
            return filename.rsplit(".", 1)[-1].lower()
        return "txt"

    @property
    def char_count(self) -> int:
        return len(self.content)


class DocumentChunk(BaseModel):
    """A slice of a document's text with positional metadata."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    doc_id: str                             # parent Document.id
    text: str
    chunk_index: int = Field(ge=0)          # 0-based position in document
    char_start: int = Field(ge=0)           # start offset in original text
    char_end: int = Field(ge=0)             # end offset (exclusive)
    page_start: int | None = None
    page_end: int | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("text")
    @classmethod
    def text_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("chunk text must not be empty")
        return v

    @property
    def char_count(self) -> int:
        return len(self.text)
