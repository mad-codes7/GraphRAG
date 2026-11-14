"""
Dynamic GraphRAG — Entity Extractor

Abstract base class and LLM-based implementation for extracting
named entities from text.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from backend.models.triplet import Entity
from backend.utils.logging import get_logger
from backend.utils.llm_client import LLMClient

logger = get_logger(__name__)


_ENTITY_SYSTEM_PROMPT = (
    "You are an entity extraction system. "
    "Identify important entities and concepts from the given text. "
    "Return only valid JSON without explanations."
)


_ENTITY_USER_PROMPT = """
Extract all important entities, concepts, subjects and actors
from the given text.

Each entity must contain:
- name: Full canonical name of the entity
- type: Category of the entity
- description: Short description based on the text

Supported entity types:
PERSON, ORGANIZATION, LOCATION, EVENT, CONCEPT,
TECHNOLOGY, DATE, WORK, OTHER.

Return a JSON array.
If no entities are found, return an empty array [].

Text:
{text}
"""


class BaseEntityExtractor(ABC):

    @abstractmethod
    def extract(self, text: str) -> list[Entity]:
        pass


class LLMEntityExtractor(BaseEntityExtractor):

    def __init__(self, llm_client: LLMClient) -> None:
        self.llm = llm_client

    def extract(self, text: str) -> list[Entity]:

        if not text.strip():
            return []

        # Prepare extraction prompt
        prompt = _ENTITY_USER_PROMPT.format(text=text)

        # Extract entities using LLM
        try:
            raw_entities: list[dict[str, Any]] = (
                self.llm.generate_json(
                    prompt=prompt,
                    system_prompt=_ENTITY_SYSTEM_PROMPT
                )
            )

        except Exception as exc:
            logger.error("Entity extraction failed: %s", exc)
            return []

        # Validate response format
        if not isinstance(raw_entities, list):
            logger.warning("Invalid entity extraction response")
            return []

        entities: list[Entity] = []

        # Process extracted entities
        for raw in raw_entities:

            try:
                name = raw.get("name", "").strip()
                entity_type = raw.get("type", "UNKNOWN")
                description = raw.get("description", "")

                # Create validated entity
                entity = Entity(
                    name=name,
                    type=entity_type,
                    description=description,
                    mentions=[name]
                )

                entities.append(entity)

            except Exception as exc:
                logger.warning(
                    "Invalid entity %s: %s",
                    raw,
                    exc
                )

        logger.info(
            "Extracted %d entities from %d characters",
            len(entities),
            len(text)
        )

        return entities