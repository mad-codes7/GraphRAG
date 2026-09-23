"""
Dynamic GraphRAG — Neo4j Graph Repository

Maps the Phase 1 :class:`~backend.models.triplet.Entity` and
:class:`~backend.models.triplet.Triplet` models onto a Neo4j property
graph.

Data model
----------
Every entity becomes a node with the ``:Entity`` label::

    (:Entity {name, id, type, description})

Every triplet becomes a directed relationship whose *type* is the
predicate::

    (:Entity {name: "Albert Einstein"})
        -[:WORKED_AT {source_chunk_id, source_doc_id, confidence}]->
    (:Entity {name: "University of Zurich"})

All writes use ``MERGE`` so re-ingesting the same data never creates
duplicate nodes or relationships (idempotent insertion). Entities are
identified by their canonical ``name`` — the natural key that the
Phase 1 normalizer already deduplicates on.
"""

from __future__ import annotations

import re
from typing import Any

from backend.models.triplet import Entity, Triplet
from backend.storage.neo4j_client import Neo4jClient
from backend.utils.logging import get_logger

logger = get_logger(__name__)

# Neo4j relationship types must match [A-Za-z_][A-Za-z0-9_]* — the
# Phase 1 predicate normaliser already produces UPPER_SNAKE_CASE, but we
# defend against anything unexpected before interpolating into Cypher
# (relationship types cannot be parameterised).
_REL_TYPE_RE = re.compile(r"[^A-Za-z0-9_]")


def _safe_rel_type(predicate: str) -> str:
    """Sanitise a predicate into a valid Neo4j relationship type."""
    cleaned = _REL_TYPE_RE.sub("_", predicate.strip().upper())
    cleaned = cleaned.strip("_")
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"REL_{cleaned}" if cleaned else "RELATED_TO"
    return cleaned


class GraphRepository:
    """Persist and query entities / relationships in Neo4j."""

    def __init__(self, client: Neo4jClient) -> None:
        self.client = client

    # ── Schema ───────────────────────────────────────────────

    def ensure_constraints(self) -> None:
        """Create a uniqueness constraint on ``Entity.name`` (idempotent).

        This both enforces node uniqueness and creates a backing index
        that makes ``MERGE`` / lookups on ``name`` fast.
        """
        self.client.run_write(
            "CREATE CONSTRAINT entity_name_unique IF NOT EXISTS "
            "FOR (e:Entity) REQUIRE e.name IS UNIQUE"
        )
        logger.debug("Ensured Entity.name uniqueness constraint")

    # ── Node creation ────────────────────────────────────────

    def upsert_entity(self, entity: Entity) -> dict[str, Any]:
        """MERGE a single entity node, returning its stored properties.

        The node is matched on ``name``. On create, all properties are
        set; on match, ``type``/``description`` are refreshed and
        ``mentions`` are unioned so no surface form is lost.
        """
        # List-union in pure Cypher (no APOC dependency): keep existing
        # mentions not already in the incoming set, then append the new set.
        query = """
        MERGE (e:Entity {name: $name})
        ON CREATE SET
            e.id = $id,
            e.type = $type,
            e.description = $description,
            e.mentions = $mentions
        ON MATCH SET
            e.type = CASE WHEN e.type = 'UNKNOWN' THEN $type ELSE e.type END,
            e.description = CASE
                WHEN size($description) > size(coalesce(e.description, ''))
                THEN $description ELSE e.description END,
            e.mentions = [x IN coalesce(e.mentions, []) WHERE NOT x IN $mentions] + $mentions
        RETURN e { .name, .id, .type, .description, .mentions } AS entity
        """
        mentions = sorted(set(entity.mentions) | {entity.name})
        rows = self.client.run_write(
            query,
            name=entity.name,
            id=entity.id,
            type=entity.type,
            description=entity.description,
            mentions=mentions,
        )
        return rows[0]["entity"] if rows else {}

    def upsert_entities(self, entities: list[Entity]) -> int:
        """MERGE many entities. Returns the count processed."""
        for ent in entities:
            self.upsert_entity(ent)
        return len(entities)

    # ── Relationship creation ────────────────────────────────

    def upsert_triplet(self, triplet: Triplet) -> dict[str, Any]:
        """MERGE a subject→object relationship for one triplet.

        Both endpoint nodes are MERGE-d first, then the typed
        relationship is MERGE-d between them. Re-running with the same
        triplet updates provenance/confidence but creates nothing new.
        """
        self.upsert_entity(triplet.subject)
        self.upsert_entity(triplet.object)

        rel_type = _safe_rel_type(triplet.predicate)
        query = f"""
        MATCH (s:Entity {{name: $subject}})
        MATCH (o:Entity {{name: $object}})
        MERGE (s)-[r:`{rel_type}`]->(o)
        ON CREATE SET
            r.predicate = $predicate,
            r.confidence = $confidence,
            r.source_chunk_id = $source_chunk_id,
            r.source_doc_id = $source_doc_id
        ON MATCH SET
            r.confidence = CASE
                WHEN $confidence > coalesce(r.confidence, 0.0)
                THEN $confidence ELSE r.confidence END,
            r.source_chunk_id = coalesce(r.source_chunk_id, $source_chunk_id),
            r.source_doc_id = coalesce(r.source_doc_id, $source_doc_id)
        RETURN s.name AS subject, type(r) AS predicate, o.name AS object,
               r.confidence AS confidence,
               r.source_chunk_id AS source_chunk_id,
               r.source_doc_id AS source_doc_id
        """
        rows = self.client.run_write(
            query,
            subject=triplet.subject.name,
            object=triplet.object.name,
            predicate=triplet.predicate,
            confidence=triplet.confidence,
            source_chunk_id=triplet.source_chunk_id,
            source_doc_id=triplet.source_doc_id,
        )
        return rows[0] if rows else {}

    def upsert_triplets(self, triplets: list[Triplet]) -> int:
        """MERGE many triplets. Returns the count processed."""
        for t in triplets:
            self.upsert_triplet(t)
        return len(triplets)

    # ── Lookups ──────────────────────────────────────────────

    def get_entity(self, name: str) -> dict[str, Any] | None:
        """Return the stored properties of an entity by name, or ``None``."""
        rows = self.client.run_read(
            "MATCH (e:Entity {name: $name}) "
            "RETURN e { .name, .id, .type, .description, .mentions } AS entity",
            name=name,
        )
        return rows[0]["entity"] if rows else None

    def find_entities(self, substring: str, limit: int = 25) -> list[dict[str, Any]]:
        """Case-insensitive search for entities whose name contains *substring*."""
        rows = self.client.run_read(
            "MATCH (e:Entity) WHERE toLower(e.name) CONTAINS toLower($q) "
            "RETURN e { .name, .id, .type, .description } AS entity "
            "ORDER BY e.name LIMIT $limit",
            q=substring,
            limit=limit,
        )
        return [r["entity"] for r in rows]

    def get_relationships(
        self,
        name: str,
        direction: str = "both",
    ) -> list[dict[str, Any]]:
        """Return relationships incident to the entity called *name*.

        Parameters
        ----------
        direction : {"out", "in", "both"}
            Whether to return outgoing, incoming, or all relationships.
        """
        if direction == "out":
            pattern = "(e:Entity {name: $name})-[r]->(other:Entity)"
        elif direction == "in":
            pattern = "(e:Entity {name: $name})<-[r]-(other:Entity)"
        else:
            pattern = "(e:Entity {name: $name})-[r]-(other:Entity)"

        rows = self.client.run_read(
            f"""
            MATCH {pattern}
            RETURN e.name AS source, type(r) AS predicate, other.name AS target,
                   startNode(r).name AS rel_start,
                   r.confidence AS confidence
            ORDER BY predicate, target
            """,
            name=name,
        )
        # Normalise into subject/object based on the relationship direction.
        out: list[dict[str, Any]] = []
        for r in rows:
            if r["rel_start"] == r["source"]:
                out.append(
                    {
                        "subject": r["source"],
                        "predicate": r["predicate"],
                        "object": r["target"],
                        "confidence": r["confidence"],
                    }
                )
            else:
                out.append(
                    {
                        "subject": r["target"],
                        "predicate": r["predicate"],
                        "object": r["source"],
                        "confidence": r["confidence"],
                    }
                )
        return out

    def k_hop(self, name: str, hops: int = 2, limit: int = 100) -> list[dict[str, Any]]:
        """Return every relationship reachable within *hops* of an entity.

        Performs a variable-length traversal from the seed entity and
        returns each edge along the discovered paths as an S-P-O row.
        Duplicate edges (same subject/predicate/object) are collapsed.
        """
        if hops < 1:
            raise ValueError("hops must be >= 1")

        query = f"""
        MATCH path = (start:Entity {{name: $name}})-[*1..{int(hops)}]-(reached:Entity)
        UNWIND relationships(path) AS r
        WITH DISTINCT startNode(r).name AS subject,
                      type(r) AS predicate,
                      endNode(r).name AS object,
                      r.confidence AS confidence
        RETURN subject, predicate, object, confidence
        ORDER BY subject, predicate, object
        LIMIT $limit
        """
        rows = self.client.run_read(query, name=name, limit=limit)
        return rows

    # ── Stats / maintenance ──────────────────────────────────

    def count_nodes(self) -> int:
        """Return the total number of ``:Entity`` nodes."""
        rows = self.client.run_read("MATCH (e:Entity) RETURN count(e) AS n")
        return rows[0]["n"] if rows else 0

    def count_relationships(self) -> int:
        """Return the total number of relationships between entities."""
        rows = self.client.run_read(
            "MATCH (:Entity)-[r]->(:Entity) RETURN count(r) AS n"
        )
        return rows[0]["n"] if rows else 0

    def clear(self) -> None:
        """Delete all ``:Entity`` nodes and their relationships.

        Intended for tests / re-ingestion. Destructive.
        """
        self.client.run_write("MATCH (e:Entity) DETACH DELETE e")
        logger.warning("Graph cleared: all Entity nodes deleted")
