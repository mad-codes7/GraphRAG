"""
Dynamic GraphRAG — Relation Extractor

Defines the abstract relation extractor interface and its LLM-backed
Subject-Predicate-Object triplet extractor.
"""

from __future__ import annotations

import abc
from typing import Any

from backend.models.triplet import Entity, Triplet
from backend.utils.llm_client import LLMClient
from backend.utils.logging import get_logger

logger = get_logger(__name__)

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


class BaseRelationExtractor(abc.ABC):
    """Abstract contract for S-P-O relation extraction providers."""

    @abc.abstractmethod
    def extract(
        self,
        text: str,
        entities: list[Entity],
    ) -> list[Triplet]:
        """Extract S-P-O triplets from text using the provided entities."""
        ...


class LLMRelationExtractor(BaseRelationExtractor):
    """Extracts Subject-Predicate-Object triplets using an LLMClient."""

    def __init__(self, llm_client: LLMClient) -> None:
        self.llm = llm_client

    def _resolve_entity(self, raw_name: str, lookup: dict[str, Entity]) -> Entity | None:
        """Resolve an entity name by exact lowercase match, falling back to substring match."""
        exact = lookup.get(raw_name.lower())
        return exact if exact is not None else self._fuzzy_match(raw_name, lookup)

    def _build_triplet(self, record: dict[str, Any], lookup: dict[str, Entity]) -> Triplet | None:
        """Parse and link one raw relation dictionary into a Triplet, or return None."""
        subj_name = record.get("subject", "").strip()
        obj_name = record.get("object", "").strip()
        predicate = record.get("predicate", "").strip()
        score = float(record.get("confidence", 1.0))

        if not subj_name or not obj_name or not predicate:
            return None

        subj_entity = self._resolve_entity(subj_name, lookup)
        obj_entity = self._resolve_entity(obj_name, lookup)
        if not subj_entity or not obj_entity:
            logger.debug("Skipping triplet — could not match entities: %s -> %s", subj_name, obj_name)
            return None

        return Triplet(
            subject=subj_entity,
            predicate=predicate,
            object=obj_entity,
            confidence=min(max(score, 0.0), 1.0),
        )

    def extract(
        self,
        text: str,
        entities: list[Entity],
    ) -> list[Triplet]:
        """Prompt the LLM to extract relationships between known entities."""
        if not text.strip() or not entities:
            return []

        lookup: dict[str, Entity] = {ent.name.lower(): ent for ent in entities}
        formatted_prompt = _RELATION_USER_PROMPT.format(
            text=text,
            entities=", ".join(ent.name for ent in entities),
        )

        try:
            payload: list[dict[str, Any]] = self.llm.generate_json(
                prompt=formatted_prompt,
                system_prompt=_RELATION_SYSTEM_PROMPT,
            )
        except Exception as exc:
            logger.error("Relation extraction failed: %s", exc)
            return []

        if not isinstance(payload, list):
            logger.warning("LLM returned non-list for relations: %s", type(payload))
            return []

        extracted: list[Triplet] = []
        for entry in payload:
            try:
                triplet = self._build_triplet(entry, lookup)
                if triplet is not None:
                    extracted.append(triplet)
            except Exception as exc:
                logger.warning("Skipping invalid relation %s: %s", entry, exc)

        logger.info(
            "Extracted %d triplets from text (%d chars, %d entities)",
            len(extracted),
            len(text),
            len(entities),
        )
        return extracted

    @staticmethod
    def _fuzzy_match(name: str, entity_map: dict[str, Entity]) -> Entity | None:
        """Fallback substring match when an entity name varies slightly."""
        needle = name.lower()
        return next(
            (entity for key, entity in entity_map.items() if needle in key or key in needle),
            None,
        )
