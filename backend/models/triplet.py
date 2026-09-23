"""
Dynamic GraphRAG — Entity, Triplet & Extraction Models

Canonical S-P-O triplet schema and supporting models for the
knowledge extraction pipeline.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator


# ── Entity ───────────────────────────────────────────────────


class Entity(BaseModel):
    """A named entity extracted from text."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    name: str                                       # canonical name
    type: str = "UNKNOWN"                           # Person, Organization, Location, …
    description: str = ""                           # brief contextual description
    mentions: list[str] = Field(default_factory=list)   # surface forms found in text
    properties: dict[str, Any] = Field(default_factory=dict)

    @field_validator("name")
    @classmethod
    def name_not_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("entity name must not be empty")
        return v

    @field_validator("type")
    @classmethod
    def normalise_type(cls, v: str) -> str:
        return v.strip().upper() or "UNKNOWN"


# ── Relationship / Triplet ───────────────────────────────────


class Triplet(BaseModel):
    """
    A Subject-Predicate-Object triple extracted from text.

    Canonical JSON form::

        {
            "subject": "Albert Einstein",
            "predicate": "WORKED_AT",
            "object": "University of Zurich"
        }
    """

    subject: Entity
    predicate: str
    object: Entity
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    source_chunk_id: str = ""
    source_doc_id: str = ""

    @field_validator("predicate")
    @classmethod
    def normalise_predicate(cls, v: str) -> str:
        """Normalise predicate to UPPER_SNAKE_CASE."""
        v = v.strip()
        if not v:
            raise ValueError("predicate must not be empty")
        # Convert spaces/hyphens to underscores, uppercase
        return v.replace(" ", "_").replace("-", "_").upper()

    def to_spo_dict(self) -> dict[str, str]:
        """Return the minimal ``{subject, predicate, object}`` dictionary."""
        return {
            "subject": self.subject.name,
            "predicate": self.predicate,
            "object": self.object.name,
        }


# ── Extraction Result ────────────────────────────────────────


class ExtractionResult(BaseModel):
    """Aggregated output of entity + relation extraction for one chunk."""

    entities: list[Entity] = Field(default_factory=list)
    triplets: list[Triplet] = Field(default_factory=list)
    source_chunk_id: str = ""
    source_doc_id: str = ""
    extracted_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    @property
    def entity_count(self) -> int:
        return len(self.entities)

    @property
    def triplet_count(self) -> int:
        return len(self.triplets)

    def spo_dicts(self) -> list[dict[str, str]]:
        """Return all triplets as simple S-P-O dictionaries."""
        return [t.to_spo_dict() for t in self.triplets]
