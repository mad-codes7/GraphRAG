"""
Dynamic GraphRAG — Neo4j Repository

Handles graph database operations (Nodes, Relationships, and basic k-hop traversals).
Uses idempotent MERGE queries to avoid duplicate structures.
"""

from __future__ import annotations

from typing import Any, Mapping

from neo4j import Session

from backend.models.triplet import Entity, Triplet
from backend.storage.neo4j_client import Neo4jClient
from backend.utils.logging import get_logger

logger = get_logger(__name__)


class Neo4jRepository:
    """Repository for managing entities and relationships in Neo4j."""

    def __init__(self, client: Neo4jClient) -> None:
        self.client = client

    def upsert_document(self, metadata: dict[str, Any]) -> None:
        """Idempotently insert or update a Document node."""
        query = """
        MERGE (d:Document {id: $document_id})
        SET d.filename = $filename,
            d.status = coalesce($status, d.status),
            d.uploaded_at = coalesce(d.uploaded_at, $uploaded_at),
            d.page_count = coalesce($page_count, d.page_count),
            d.chunk_count = coalesce($chunk_count, d.chunk_count),
            d.entity_count = coalesce($entity_count, d.entity_count),
            d.relationship_count = coalesce($relationship_count, d.relationship_count),
            d.error_message = $error_message,
            d.updated_at = datetime()
        """
        with self.client.get_session() as session:
            session.run(query, parameters=metadata)

    def upsert_chunk(self, chunk_id: str, doc_id: str, text: str, chunk_index: int, page_start: int | None, page_end: int | None) -> None:
        """Idempotently insert a Chunk node and link it to its Document."""
        query = """
        MATCH (d:Document {id: $doc_id})
        MERGE (c:Chunk {id: $chunk_id})
        SET c.text = $text,
            c.chunk_index = $chunk_index,
            c.page_start = $page_start,
            c.page_end = $page_end,
            c.updated_at = datetime()
        MERGE (d)-[:CONTAINS]->(c)
        """
        params = {
            "doc_id": doc_id,
            "chunk_id": chunk_id,
            "text": text,
            "chunk_index": chunk_index,
            "page_start": page_start,
            "page_end": page_end,
        }
        with self.client.get_session() as session:
            session.run(query, parameters=params)

    def link_chunk_to_entity(self, chunk_id: str, entity_name: str, entity_type: str) -> None:
        """Create a MENTIONS relationship from a Chunk to an Entity."""
        query = """
        MATCH (c:Chunk {id: $chunk_id})
        MATCH (e:Entity {name: $entity_name, type: $entity_type})
        MERGE (c)-[r:MENTIONS]->(e)
        SET r.updated_at = datetime()
        """
        params = {
            "chunk_id": chunk_id,
            "entity_name": entity_name,
            "entity_type": entity_type,
        }
        with self.client.get_session() as session:
            session.run(query, parameters=params)

    def get_document_by_id(self, document_id: str) -> dict[str, Any] | None:
        query = "MATCH (d:Document {id: $document_id}) RETURN d LIMIT 1"
        with self.client.get_session() as session:
            result = session.run(query, parameters={"document_id": document_id})
            record = result.single()
            if record:
                return dict(record["d"])
        return None

    def get_all_documents(self) -> list[dict[str, Any]]:
        query = "MATCH (d:Document) RETURN d ORDER BY d.uploaded_at DESC"
        with self.client.get_session() as session:
            result = session.run(query)
            docs = []
            for record in result:
                d = dict(record["d"])
                # Convert any neo4j.time.DateTime objects to ISO string
                for k, v in d.items():
                    if hasattr(v, "iso_format"):
                        d[k] = v.iso_format()
                
                # Map neo4j 'id' to 'document_id' for frontend
                if "id" in d:
                    d["document_id"] = d.pop("id")
                    
                docs.append(d)
            return docs

    def upsert_entity(self, entity: Entity) -> None:
        """Idempotently insert or update an Entity node.
        
        Nodes are merged on `name` + `type`. Properties are updated
        if they've changed.
        """
        query = """
        MERGE (e:Entity {name: $name, type: $type})
        SET e.id = coalesce(e.id, $id),
            e.description = $description,
            e.mentions = $mentions,
            e.updated_at = datetime()
        """
        params = {
            "id": entity.id,
            "name": entity.name,
            "type": entity.type,
            "description": entity.description,
            "mentions": entity.mentions,
        }
        
        with self.client.get_session() as session:
            session.run(query, parameters=params)
            
    def upsert_triplet(self, triplet: Triplet) -> None:
        """Idempotently insert a Triplet as two nodes and a relationship.
        
        First upserts both the subject and object nodes, then MERGEs the relationship.
        """
        # Ensure entities exist first
        self.upsert_entity(triplet.subject)
        self.upsert_entity(triplet.object)
        
        # Cypher parameters cannot parameterize relationship types, so we must
        # string format it. We trust triplet.predicate because it's validated
        # and normalized to UPPER_SNAKE_CASE by Pydantic.
        rel_type = triplet.predicate
        
        query = f"""
        MATCH (s:Entity {{name: $subject_name, type: $subject_type}})
        MATCH (o:Entity {{name: $object_name, type: $object_type}})
        MERGE (s)-[r:{rel_type}]->(o)
        SET r.confidence = $confidence,
            r.source_chunk_id = $source_chunk_id,
            r.source_doc_id = $source_doc_id,
            r.updated_at = datetime()
        """
        
        params = {
            "subject_name": triplet.subject.name,
            "subject_type": triplet.subject.type,
            "object_name": triplet.object.name,
            "object_type": triplet.object.type,
            "confidence": triplet.confidence,
            "source_chunk_id": triplet.source_chunk_id,
            "source_doc_id": triplet.source_doc_id,
        }
        
        with self.client.get_session() as session:
            session.run(query, parameters=params)

    def get_entity_by_name(self, name: str) -> dict[str, Any] | None:
        """Lookup a single entity node by exact name."""
        query = """
        MATCH (e:Entity {name: $name})
        RETURN e
        LIMIT 1
        """
        with self.client.get_session() as session:
            result = session.run(query, parameters={"name": name})
            record = result.single()
            if record:
                return dict(record["e"])
        return None

    def get_k_hop_neighborhood(self, entity_name: str, k: int = 2) -> list[dict[str, Any]]:
        """Retrieve up to a k-hop subgraph around a target entity.
        
        Returns a list of dicts representing paths: 
        [{"subject": ..., "predicate": ..., "object": ...}]
        """
        query = f"""
        MATCH p = (start:Entity {{name: $name}})-[*1..{k}]-(connected:Entity)
        WHERE all(n IN nodes(p) WHERE 'Entity' IN labels(n))
        RETURN p
        """
        paths = []
        with self.client.get_session() as session:
            result = session.run(query, parameters={"name": entity_name})
            for record in result:
                path_obj = record["p"]
                
                # Extract nodes in sequence
                nodes = [dict(n) for n in path_obj.nodes]
                
                # Extract relationships in sequence, capturing type and actual direction
                rels = []
                for r in path_obj.relationships:
                    # In neo4j python driver, a Relationship has nodes (start_node, end_node)
                    # We only need the type and the direction (which we can infer or explicitly store)
                    # For simplicity, we just store type, source name and target name
                    rels.append({
                        "type": r.type,
                        "source": dict(r.start_node).get("name"),
                        "target": dict(r.end_node).get("name")
                    })
                
                paths.append({
                    "nodes": nodes,
                    "relationships": rels,
                    "path_length": len(rels)
                })
        return paths

    def get_document_subgraph(self, document_id: str) -> dict[str, Any]:
        """Retrieve all entities and relationships extracted from a specific document."""
        query = """
        MATCH (s:Entity)-[r]->(o:Entity)
        WHERE r.source_doc_id = $document_id
        RETURN s, r, o
        """
        nodes_dict = {}
        relationships = []
        
        with self.client.get_session() as session:
            result = session.run(query, parameters={"document_id": document_id})
            for record in result:
                s = dict(record["s"])
                o = dict(record["o"])
                r = record["r"]
                
                # Convert any neo4j.time.DateTime objects to ISO string
                for d in [s, o]:
                    for k, v in d.items():
                        if hasattr(v, "iso_format"):
                            d[k] = v.iso_format()
                
                nodes_dict[s["name"]] = s
                nodes_dict[o["name"]] = o
                
                relationships.append({
                    "source": s.get("name"),
                    "target": o.get("name"),
                    "type": r.type
                })
                
        return {
            "nodes": list(nodes_dict.values()),
            "relationships": relationships
        }

    def clear_database(self) -> None:
        """DANGER: Delete all nodes and relationships. (For tests)"""
        query = "MATCH (n) DETACH DELETE n"
        with self.client.get_session() as session:
            session.run(query)
