"""
Dynamic GraphRAG — Entity Normalizer

Standardizes entity surface forms (whitespace, casing, and substring aliases)
within each entity type so duplicate mentions resolve to one canonical entity.
"""

from __future__ import annotations

from collections import defaultdict
import re

from backend.models.triplet import Entity
from backend.utils.logging import get_logger

logger = get_logger(__name__)


class EntityNormalizer:
    """Canonicalizes entity names and merges same-type surface aliases."""

    def normalize(self, entities: list[Entity]) -> list[Entity]:
        """Standardize names and consolidate matching entities per entity type."""
        if not entities:
            return []

        for item in entities:
            item.name = self._normalize_name(item.name)

        grouped_by_type: dict[str, list[Entity]] = defaultdict(list)
        for item in entities:
            grouped_by_type[item.type].append(item)

        consolidated: list[Entity] = []
        for group_items in grouped_by_type.values():
            consolidated.extend(self._merge_group(group_items))

        logger.debug("Normalized %d entities -> %d unique entities", len(entities), len(consolidated))
        return consolidated

    def normalize_name(self, name: str) -> str:
        """Normalize a single entity name string."""
        return self._normalize_name(name)

    @staticmethod
    def _normalize_name(name: str) -> str:
        """Collapse repeated whitespace and title-case non-acronym names."""
        collapsed = re.sub(r"\s+", " ", name).strip()
        return collapsed if collapsed.isupper() else collapsed.title()

    @staticmethod
    def _merge_group(group: list[Entity]) -> list[Entity]:
        """Merge shorter alias forms into the longest canonical entity in a group."""
        group.sort(key=lambda item: len(item.name), reverse=True)
        kept: list[Entity] = []

        for candidate in group:
            target = next((canon for canon in kept if _is_name_match(candidate.name, canon.name)), None)
            if target is not None:
                target.mentions = sorted(set(target.mentions) | set(candidate.mentions) | {candidate.name})
                if len(candidate.description) > len(target.description):
                    target.description = candidate.description
            else:
                candidate.mentions = sorted(set(candidate.mentions) | {candidate.name})
                kept.append(candidate)

        return kept


def _is_name_match(short: str, long: str) -> bool:
    """Return True if *short* matches *long* as an exact, whole-word, or surname alias."""
    short_norm = short.lower().strip()
    long_norm = long.lower().strip()

    if short_norm == long_norm:
        return True
    if re.search(rf"\b{re.escape(short_norm)}\b", long_norm):
        return True

    short_tokens = short_norm.split()
    long_tokens = long_norm.split()
    return bool(
        len(short_tokens) == 1
        and long_tokens
        and short_tokens[-1] == long_tokens[-1]
    )
