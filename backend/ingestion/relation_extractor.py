"""
Dynamic GraphRAG — Relation Extractor

Abstract base class and LLM-based implementation for extracting
Subject-Predicate-Object triplets from text given a set of entities.
"""

from __future__ import annotations

import abc
from typing import Any

from backend.models.triplet import Entity, Triplet
from backend.utils.logging import get_logger
from backend.utils.llm_client import LLMClient

logger = get_logger(__name__)

# ── Extraction prompt ────────────────────────────────────────

_RELATION_SYSTEM_PROMPT = (
    "You are a precise Relation Extraction system. "
    "Given text and a list of entities, extract all relationships "
    "between the entities as Subject-Predicate-Object triplets. "
    "Return ONLY valid JSON, no explanations."
)

_RELATION_USER_PROMPT = """\
Given the following text and list of entities, extract all relationships
between the entities.

For each relationship provide:
- "subject": the exact entity name (must be from the entity list)
- "predicate": the relationship type as a verb phrase (e.g., "worked_at", "founded", "located_in", "developed", "studied_at", "part_of", "related_to")
- "object": the exact entity name (must be from the entity list)
- "confidence": a float between 0.0 and 1.0

Use descriptive predicate names. Common predicates include:
WORKED_AT, STUDIED_AT, LOCATED_IN, DEVELOPED, FOUNDED, PART_OF,
BORN_IN, PUBLISHED, RECEIVED, CONTRIBUTED_TO, COLLABORATED_WITH,
MEMBER_OF, CREATED, INFLUENCED, SUCCEEDED_BY, PRECEDED_BY,
HAS_MEMBER, REQUIRES, ALLOWS, DEFINES, CONTAINS, CONSISTS_OF

But you are NOT limited to these — use the most accurate predicate.

Return a JSON array of objects. If no relationships are found, return [].

Entities:
{entities}

Text:
\"\"\"
{text}
\"\"\"
"""


# ── Abstract Base ────────────────────────────────────────────


class BaseRelationExtractor(abc.ABC):
    """Abstract interface for relation extraction.

    Subclass this to plug in different extraction approaches.
    """

    @abc.abstractmethod
    def extract(
        self,
        text: str,
        entities: list[Entity],
    ) -> list[Triplet]:
        """Extract S-P-O triplets from *text* given known *entities*."""
        ...


# ── LLM Implementation ──────────────────────────────────────


class LLMRelationExtractor(BaseRelationExtractor):
    """Extract relations using a configured LLM provider."""

    def __init__(self, llm_client: LLMClient) -> None:
        self.llm = llm_client

    def extract(
        self,
        text: str,
        entities: list[Entity],
    ) -> list[Triplet]:
        """Call the LLM to extract relations, validate with Pydantic."""
        if not text.strip() or not entities:
            return []

        entity_names = [e.name for e in entities]
        # Build a lookup for quick entity matching
        entity_map: dict[str, Entity] = {
            e.name.lower(): e for e in entities
        }

        prompt = _RELATION_USER_PROMPT.format(
            text=text,
            entities=", ".join(entity_names),
        )

        try:
            raw_relations: list[dict[str, Any]] = self.llm.generate_json(
                prompt=prompt,
                system_prompt=_RELATION_SYSTEM_PROMPT,
            )
        except Exception as exc:
            logger.error("Relation extraction failed: %s", exc)
            return []

        if not isinstance(raw_relations, list):
            logger.warning("LLM returned non-list for relations: %s", type(raw_relations))
            return []

        triplets: list[Triplet] = []
        for raw in raw_relations:
            try:
                subj_name = raw.get("subject", "").strip()
                obj_name = raw.get("object", "").strip()
                predicate = raw.get("predicate", "").strip()
                confidence = float(raw.get("confidence", 1.0))

                if not subj_name or not obj_name or not predicate:
                    continue

                # Match entities (case-insensitive)
                subj_entity = entity_map.get(subj_name.lower())
                obj_entity = entity_map.get(obj_name.lower())

                # If the LLM used a slightly different name, try substring match
                if not subj_entity:
                    subj_entity = self._fuzzy_match(subj_name, entity_map)
                if not obj_entity:
                    obj_entity = self._fuzzy_match(obj_name, entity_map)

                if not subj_entity or not obj_entity:
                    logger.debug(
                        "Skipping triplet — could not match entities: %s -> %s",
                        subj_name,
                        obj_name,
                    )
                    continue

                triplet = Triplet(
                    subject=subj_entity,
                    predicate=predicate,
                    object=obj_entity,
                    confidence=min(max(confidence, 0.0), 1.0),
                )
                triplets.append(triplet)
            except Exception as exc:
                logger.warning("Skipping invalid relation %s: %s", raw, exc)

        logger.info(
            "Extracted %d triplets from text (%d chars, %d entities)",
            len(triplets),
            len(text),
            len(entities),
        )
        return triplets

    @staticmethod
    def _fuzzy_match(name: str, entity_map: dict[str, Entity]) -> Entity | None:
        """Simple substring-based fuzzy matching for entity names."""
        name_lower = name.lower()
        for key, entity in entity_map.items():
            if name_lower in key or key in name_lower:
                return entity
        return None
