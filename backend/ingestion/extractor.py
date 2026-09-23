"""
Dynamic GraphRAG — Entity Extractor

Abstract base class and LLM-based implementation for extracting
named entities from text.
"""

from __future__ import annotations

import abc
from typing import Any

from backend.models.triplet import Entity
from backend.utils.logging import get_logger
from backend.utils.llm_client import LLMClient

logger = get_logger(__name__)

# ── Extraction prompt ────────────────────────────────────────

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


# ── Abstract Base ────────────────────────────────────────────


class BaseEntityExtractor(abc.ABC):
    """Abstract interface for entity extraction.

    Subclass this to plug in different extraction providers
    (LLM-based, GLiNER, spaCy, etc.).
    """

    @abc.abstractmethod
    def extract(self, text: str) -> list[Entity]:
        """Extract entities from *text* and return Entity models."""
        ...


# ── LLM Implementation ──────────────────────────────────────


class LLMEntityExtractor(BaseEntityExtractor):
    """Extract entities using a configured LLM provider."""

    def __init__(self, llm_client: LLMClient) -> None:
        self.llm = llm_client

    def extract(self, text: str) -> list[Entity]:
        """Call the LLM to extract entities, validate with Pydantic."""
        if not text.strip():
            return []

        prompt = _ENTITY_USER_PROMPT.format(text=text)

        try:
            raw_entities: list[dict[str, Any]] = self.llm.generate_json(
                prompt=prompt,
                system_prompt=_ENTITY_SYSTEM_PROMPT,
            )
        except Exception as exc:
            logger.error("Entity extraction failed: %s", exc)
            return []

        if not isinstance(raw_entities, list):
            logger.warning("LLM returned non-list for entities: %s", type(raw_entities))
            return []

        entities: list[Entity] = []
        for raw in raw_entities:
            try:
                entity = Entity(
                    name=raw.get("name", "").strip(),
                    type=raw.get("type", "UNKNOWN"),
                    description=raw.get("description", ""),
                    mentions=[raw.get("name", "").strip()],
                )
                entities.append(entity)
            except Exception as exc:
                logger.warning("Skipping invalid entity %s: %s", raw, exc)

        logger.info("Extracted %d entities from text (%d chars)", len(entities), len(text))
        return entities
