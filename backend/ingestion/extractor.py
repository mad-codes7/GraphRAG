"""
Dynamic GraphRAG — Entity Extractor

Defines the abstract entity extractor interface and its LLM-backed
implementation.
"""

from __future__ import annotations

import abc
from typing import Any

from backend.models.triplet import Entity
from backend.utils.llm_client import LLMClient
from backend.utils.logging import get_logger

logger = get_logger(__name__)

_ENTITY_SYSTEM_PROMPT = (
    "You are a precise Entity Extraction system. "
    "Extract all notable entities, concepts, subjects, and actors from the given text. "
    "Return ONLY valid JSON, no explanations."
)

_ENTITY_USER_PROMPT = """\
Extract all entities, concepts, subjects, and actors from the following text.

For each entity provide:
- "name": the canonical full name
- "type": one of: PERSON, ORGANIZATION, LOCATION, EVENT, CONCEPT, TECHNOLOGY, DATE, WORK, OTHER
- "description": a one-sentence description based on the context

Return a JSON array of objects. If no entities are found, return [].

Text:
\"\"\"
{text}
\"\"\"
"""


class BaseEntityExtractor(abc.ABC):
    """Abstract contract for entity extraction providers."""

    @abc.abstractmethod
    def extract(self, text: str) -> list[Entity]:
        """Extract Entity objects from the given text."""
        ...


class LLMEntityExtractor(BaseEntityExtractor):
    """Extracts structured entities via an LLMClient JSON prompt."""

    def __init__(self, llm_client: LLMClient) -> None:
        self.llm = llm_client

    @staticmethod
    def _build_entity(item: dict[str, Any]) -> Entity:
        """Convert a raw JSON object into a validated Entity model."""
        clean_name = item.get("name", "").strip()
        return Entity(
            name=clean_name,
            type=item.get("type", "UNKNOWN"),
            description=item.get("description", ""),
            mentions=[clean_name],
        )

    def extract(self, text: str) -> list[Entity]:
        """Prompt the LLM for entities and return validated Entity models."""
        if not text.strip():
            return []

        formatted_prompt = _ENTITY_USER_PROMPT.format(text=text)
        try:
            payload: list[dict[str, Any]] = self.llm.generate_json(
                prompt=formatted_prompt,
                system_prompt=_ENTITY_SYSTEM_PROMPT,
            )
        except Exception as exc:
            logger.error("Entity extraction failed: %s", exc)
            return []

        if not isinstance(payload, list):
            logger.warning("LLM returned non-list for entities: %s", type(payload))
            return []

        extracted: list[Entity] = []
        for entry in payload:
            try:
                extracted.append(self._build_entity(entry))
            except Exception as exc:
                logger.warning("Skipping invalid entity %s: %s", entry, exc)

        logger.info("Extracted %d entities from text (%d chars)", len(extracted), len(text))
        return extracted
