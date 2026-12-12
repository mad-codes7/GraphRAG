"""
Dynamic GraphRAG — Entity Normalizer

Basic normalization layer that standardizes entity names so that
surface-form variations (e.g. "Albert Einstein", "Einstein",
"A. Einstein") can be mapped to a single canonical entity.

This is a lightweight first version. A more sophisticated entity-
resolution algorithm will be added in later phases.
"""
from __future__ import annotations

import re
from collections import defaultdict

from backend.models.triplet import Entity
from backend.utils.logging import get_logger

logger = get_logger(__name__)


class EntityNormalizer:

    def normalize(self, entities: list[Entity]) -> list[Entity]:

        if not entities:
            return []

        # Normalize entity names
        for entity in entities:
            entity.name = self._normalize_name(entity.name)

        # Group entities by type
        by_type: dict[str, list[Entity]] = defaultdict(list)

        for entity in entities:
            by_type[entity.type].append(entity)

        merged: list[Entity] = []

        # Merge duplicate entities
        for group in by_type.values():
            merged.extend(self._merge_group(group))

        logger.debug(
            "Normalized %d entities into %d unique entities",
            len(entities),
            len(merged)
        )

        return merged

    def normalize_name(self, name: str) -> str:

        return self._normalize_name(name)

    @staticmethod
    def _normalize_name(name: str) -> str:

        # Remove extra whitespace
        name = re.sub(r"\s+", " ", name).strip()

        # Preserve uppercase acronyms
        if not name.isupper():
            name = name.title()

        return name

    @staticmethod
    def _merge_group(group: list[Entity]) -> list[Entity]:

        # Prefer longer entity names
        group.sort(
            key=lambda entity: len(entity.name),
            reverse=True
        )

        canonical: list[Entity] = []

        for entity in group:

            matched = False

            for existing in canonical:

                if _is_name_match(entity.name, existing.name):

                    # Combine entity mentions
                    mentions = (
                        set(existing.mentions)
                        | set(entity.mentions)
                        | {entity.name}
                    )

                    existing.mentions = sorted(mentions)

                    # Keep the more detailed description
                    if len(entity.description) > len(existing.description):
                        existing.description = entity.description

                    matched = True
                    break

            # Add entity if no matching entity exists
            if not matched:

                entity.mentions = sorted(
                    set(entity.mentions) | {entity.name}
                )

                canonical.append(entity)

        return canonical


def _is_name_match(short: str, long: str) -> bool:

    short = short.lower().strip()
    long = long.lower().strip()

    # Exact name matching
    if short == long:
        return True

    # Whole-word substring matching
    if re.search(rf"\b{re.escape(short)}\b", long):
        return True

    # Last-name matching
    short_parts = short.split()
    long_parts = long.split()

    if (
        short_parts
        and long_parts
        and short_parts[-1] == long_parts[-1]
        and len(short_parts) == 1
    ):
        return True

    return False