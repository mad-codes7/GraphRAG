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
    """Normalize and deduplicate entities within an extraction result.

    Strategy:
    1. Canonical name → title-cased, whitespace-collapsed.
    2. Merge entities whose names are substrings of each other
       (e.g. "Einstein" ⊂ "Albert Einstein") *and* share the same type.
    3. Accumulate all surface-form mentions.
    """

    def normalize(self, entities: list[Entity]) -> list[Entity]:
        """Return a deduplicated, normalized list of entities."""
        if not entities:
            return []

        # Step 1: normalise individual names
        for ent in entities:
            ent.name = self._normalize_name(ent.name)

        # Step 2: group by type, then merge within each group
        by_type: dict[str, list[Entity]] = defaultdict(list)
        for ent in entities:
            by_type[ent.type].append(ent)

        merged: list[Entity] = []
        for ent_type, group in by_type.items():
            merged.extend(self._merge_group(group))

        logger.debug(
            "Normalized %d entities → %d unique entities",
            len(entities),
            len(merged),
        )
        return merged

    def normalize_name(self, name: str) -> str:
        """Public access to the name normalizer."""
        return self._normalize_name(name)

    # ── Private helpers ──────────────────────────────────────

    @staticmethod
    def _normalize_name(name: str) -> str:
        """Collapse whitespace and apply title-case."""
        name = re.sub(r"\s+", " ", name).strip()
        # Title-case but preserve all-uppercase acronyms (e.g. "NASA")
        if not name.isupper():
            name = name.title()
        return name

    @staticmethod
    def _merge_group(group: list[Entity]) -> list[Entity]:
        """Merge entities within the same type group by substring matching.

        The longest name is chosen as canonical. Shorter names that are
        substrings of the longer name are absorbed.
        """
        # Sort longest-name-first so canonical forms are preferred
        group.sort(key=lambda e: len(e.name), reverse=True)

        canonical: list[Entity] = []

        for entity in group:
            merged_into = None
            for canon in canonical:
                if _is_name_match(entity.name, canon.name):
                    # Absorb: add mentions, keep the longer canonical name
                    all_mentions = set(canon.mentions) | set(entity.mentions) | {entity.name}
                    canon.mentions = sorted(all_mentions)
                    # Prefer the longer description
                    if len(entity.description) > len(canon.description):
                        canon.description = entity.description
                    merged_into = canon
                    break

            if merged_into is None:
                entity.mentions = sorted(set(entity.mentions) | {entity.name})
                canonical.append(entity)

        return canonical


def _is_name_match(short: str, long: str) -> bool:
    """Check if *short* is a plausible alias for *long*.

    Rules:
    - Exact match (case-insensitive).
    - *short* is a whole-word substring of *long* (case-insensitive).
    - Last-name match: last token of *short* equals last token of *long*.
    """
    s = short.lower().strip()
    l = long.lower().strip()

    if s == l:
        return True
        
    # Whole-word substring match
    if re.search(rf"\b{re.escape(s)}\b", l):
        return True

    # Last-name heuristic
    s_parts = s.split()
    l_parts = l.split()
    if s_parts and l_parts and s_parts[-1] == l_parts[-1] and len(s_parts) == 1:
        return True

    return False
