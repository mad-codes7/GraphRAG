from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from backend.models.triplet import Entity, Triplet
from backend.utils.logging import get_logger
from backend.utils.llm_client import LLMClient

logger = get_logger(__name__)


RELATION_SYSTEM_PROMPT = (
    "You are a precise relation extraction system. "
    "Extract relationships between the given entities "
    "as Subject-Predicate-Object triplets. "
    "Return only valid JSON without explanations."
)


RELATION_USER_PROMPT = """
Extract relationships between the given entities using the text.

Each relationship must contain:
- subject: Entity name from the given list
- predicate: Relationship between the entities
- object: Entity name from the given list
- confidence: A number between 0.0 and 1.0

Example predicates:
WORKED_AT, STUDIED_AT, LOCATED_IN, DEVELOPED, FOUNDED,
PART_OF, CREATED, CONTAINS, REQUIRES, RELATED_TO,
PUBLISHED, MEMBER_OF, CONTRIBUTED_TO, COLLABORATED_WITH.

Use the most appropriate predicate for each relationship.

Return a JSON array.
If no relationships exist, return an empty array [].

Entities:
{entities}

Text:
{text}
"""


class BaseRelationExtractor(ABC):

    @abstractmethod
    def extract(
        self,
        text: str,
        entities: list[Entity]
    ) -> list[Triplet]:
        pass


class LLMRelationExtractor(BaseRelationExtractor):

    def __init__(self, llm_client: LLMClient) -> None:
        self.llm = llm_client

    def extract(
        self,
        text: str,
        entities: list[Entity]
    ) -> list[Triplet]:

        if not text.strip() or not entities:
            return []

        # Create entity lookup table
        entity_names = [entity.name for entity in entities]

        entity_map = {
            entity.name.lower(): entity
            for entity in entities
        }

        # Prepare prompt
        prompt = RELATION_USER_PROMPT.format(
            text=text,
            entities=", ".join(entity_names)
        )

        # Extract relationships using LLM
        try:
            raw_relations: list[dict[str, Any]] = (
                self.llm.generate_json(
                    prompt=prompt,
                    system_prompt=RELATION_SYSTEM_PROMPT
                )
            )

        except Exception as exc:
            logger.error("Relation extraction failed: %s", exc)
            return []

        if not isinstance(raw_relations, list):
            logger.warning("Invalid relationship response")
            return []

        triplets: list[Triplet] = []

        # Process each extracted relationship
        for raw in raw_relations:

            try:
                subject = raw.get("subject", "").strip()
                predicate = raw.get("predicate", "").strip()
                obj = raw.get("object", "").strip()

                confidence = float(
                    raw.get("confidence", 1.0)
                )

                if not subject or not predicate or not obj:
                    continue

                # Find corresponding entities
                subject_entity = entity_map.get(subject.lower())
                object_entity = entity_map.get(obj.lower())

                # Try fuzzy matching when exact matching fails
                if not subject_entity:
                    subject_entity = self._fuzzy_match(
                        subject, entity_map
                    )

                if not object_entity:
                    object_entity = self._fuzzy_match(
                        obj, entity_map
                    )

                if not subject_entity or not object_entity:
                    logger.debug(
                        "Unmatched entities: %s -> %s",
                        subject,
                        obj
                    )
                    continue

                # Create a validated triplet
                triplet = Triplet(
                    subject=subject_entity,
                    predicate=predicate,
                    object=object_entity,
                    confidence=max(0.0, min(confidence, 1.0))
                )

                triplets.append(triplet)

            except Exception as exc:
                logger.warning(
                    "Invalid relationship %s: %s",
                    raw,
                    exc
                )

        logger.info(
            "Extracted %d triplets from %d characters "
            "and %d entities",
            len(triplets),
            len(text),
            len(entities)
        )

        return triplets

    @staticmethod
    def _fuzzy_match(
        name: str,
        entity_map: dict[str, Entity]
    ) -> Entity | None:

        name = name.lower()

        for key, entity in entity_map.items():

            if name in key or key in name:
                return entity

        return None