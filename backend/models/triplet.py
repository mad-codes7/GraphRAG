from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator


class Entity(BaseModel):

    id: str = Field(default_factory=lambda: str(uuid4()))

    name: str
    type: str = "UNKNOWN"
    description: str = ""

    mentions: list[str] = Field(default_factory=list)

    properties: dict[str, Any] = Field(default_factory=dict)

    # Validate entity name
    @field_validator("name")
    @classmethod
    def name_not_empty(cls, value: str) -> str:

        value = value.strip()

        if not value:
            raise ValueError("Entity name must not be empty")

        return value

    # Standardize entity type
    @field_validator("type")
    @classmethod
    def normalise_type(cls, value: str) -> str:

        return value.strip().upper() or "UNKNOWN"


class Triplet(BaseModel):

    subject: Entity
    predicate: str
    object: Entity

    confidence: float = Field(
        default=1.0,
        ge=0.0,
        le=1.0
    )

    source_chunk_id: str = ""
    source_doc_id: str = ""

    # Standardize relationship name
    @field_validator("predicate")
    @classmethod
    def normalise_predicate(cls, value: str) -> str:

        value = value.strip()

        if not value:
            raise ValueError("Predicate must not be empty")

        return value.replace(" ", "_").replace("-", "_").upper()

    # Convert triplet into a simple dictionary
    def to_spo_dict(self) -> dict[str, str]:

        return {
            "subject": self.subject.name,
            "predicate": self.predicate,
            "object": self.object.name
        }


class ExtractionResult(BaseModel):

    entities: list[Entity] = Field(default_factory=list)

    triplets: list[Triplet] = Field(default_factory=list)

    source_chunk_id: str = ""
    source_doc_id: str = ""

    extracted_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    # Return total number of entities
    @property
    def entity_count(self) -> int:

        return len(self.entities)

    # Return total number of triplets
    @property
    def triplet_count(self) -> int:

        return len(self.triplets)

    # Convert all triplets into dictionaries
    def spo_dicts(self) -> list[dict[str, str]]:

        return [
            triplet.to_spo_dict()
            for triplet in self.triplets
        ]