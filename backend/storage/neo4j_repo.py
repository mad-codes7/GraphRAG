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
from backend.storage.revisions import revisions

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
            d.processed_chunks = coalesce($processed_chunks, d.processed_chunks, 0),
            d.reused_chunks = coalesce($reused_chunks, d.reused_chunks, 0),
            d.source_url = coalesce($source_url, d.source_url),
            d.entity_count = coalesce($entity_count, d.entity_count),
            d.relationship_count = coalesce($relationship_count, d.relationship_count),
            d.error_message = $error_message,
            d.updated_at = datetime()
        """
        with self.client.get_session() as session:
            session.run(query, parameters={"reused_chunks": 0, "source_url": None, **metadata})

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

    def get_document_chunks(self, document_id: str) -> list[dict[str, Any]]:
        """Retrieve all Chunk nodes for a document ordered by chunk_index."""
        query = """
        MATCH (d:Document {id: $document_id})-[:CONTAINS]->(c:Chunk)
        RETURN c
        ORDER BY c.chunk_index ASC
        """
        chunks: list[dict[str, Any]] = []
        with self.client.get_session() as session:
            result = session.run(query, parameters={"document_id": document_id})
            for record in result:
                c = dict(record["c"])
                for k, v in c.items():
                    if hasattr(v, "iso_format"):
                        c[k] = v.iso_format()
                chunks.append(c)
        return chunks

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
        MERGE (s)-[r:{rel_type} {{source_doc_id: $source_doc_id, source_chunk_id: $source_chunk_id}}]->(o)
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
            "source_chunk_id": triplet.source_chunk_id or "",
            "source_doc_id": triplet.source_doc_id or "",
        }
        
        with self.client.get_session() as session:
            session.run(query, parameters=params)

    def get_entity_by_name(
        self,
        name: str,
        document_ids: list[str] | None = None,
    ) -> dict[str, Any] | None:
        """Lookup a single entity node by exact name, optionally scoped to document_ids."""
        if document_ids is not None and len(document_ids) == 0:
            return None

        if document_ids:
            query = """
            MATCH (e:Entity {name: $name})
            WHERE EXISTS {
                MATCH (d:Document)-[:CONTAINS]->(:Chunk)-[:MENTIONS]->(e)
                WHERE d.id IN $document_ids
            } OR EXISTS {
                MATCH (e)-[r]-(:Entity)
                WHERE r.source_doc_id IN $document_ids
            }
            RETURN e
            LIMIT 1
            """
            params: dict[str, Any] = {"name": name, "document_ids": document_ids}
        else:
            query = """
            MATCH (e:Entity {name: $name})
            RETURN e
            LIMIT 1
            """
            params = {"name": name}

        with self.client.get_session() as session:
            result = session.run(query, parameters=params)
            record = result.single()
            if record:
                return dict(record["e"])
        return None

    def get_k_hop_neighborhood(
        self,
        entity_name: str,
        k: int = 2,
        document_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Retrieve up to a k-hop subgraph around a target entity.
        
        Returns a list of dicts representing paths: 
        [{"subject": ..., "predicate": ..., "object": ...}]
        """
        if document_ids is not None and len(document_ids) == 0:
            return []

        if document_ids:
            query = f"""
            MATCH p = (start:Entity {{name: $name}})-[*1..{k}]-(connected:Entity)
            WHERE all(n IN nodes(p) WHERE 'Entity' IN labels(n))
              AND all(r IN relationships(p) WHERE r.source_doc_id IN $document_ids)
            RETURN p
            """
            params: dict[str, Any] = {"name": entity_name, "document_ids": document_ids}
        else:
            query = f"""
            MATCH p = (start:Entity {{name: $name}})-[*1..{k}]-(connected:Entity)
            WHERE all(n IN nodes(p) WHERE 'Entity' IN labels(n))
            RETURN p
            """
            params = {"name": entity_name}

        if not 1 <= k <= 5:
            raise ValueError("Graph hops must be between 1 and 5")
        params["excluded"] = revisions.excluded_ids()
        query = query.replace("RETURN p", "AND all(r IN relationships(p) WHERE NOT coalesce(r.source_doc_id, '') IN $excluded) RETURN p LIMIT 200")
        paths = []
        with self.client.get_session() as session:
            result = session.run(query, parameters=params)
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
                        "target": dict(r.end_node).get("name"),
                        "source_doc_id": r.get("source_doc_id"),
                        "source_chunk_id": r.get("source_chunk_id"),
                        "confidence": r.get("confidence"),
                        "updated_at": str(r.get("updated_at") or ""),
                    })
                
                paths.append({
                    "nodes": nodes,
                    "relationships": rels,
                    "path_length": len(rels)
                })
        return paths

    def get_chunks_by_ids(self, chunk_ids: list[str]) -> list[dict[str, Any]]:
        if not chunk_ids:
            return []
        query = """
        MATCH (d:Document)-[:CONTAINS]->(c:Chunk)
        WHERE c.id IN $chunk_ids AND NOT d.id IN $excluded
        RETURN c, d.id AS document_id, d.filename AS filename
        LIMIT 20
        """
        with self.client.get_session() as session:
            return [{**dict(row["c"]), "document_id": row["document_id"], "filename": row["filename"]}
                    for row in session.run(query, parameters={"chunk_ids": chunk_ids[:20], "excluded": revisions.excluded_ids()})]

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
                    "type": r.type,
                    "source_doc_id": r.get("source_doc_id"),
                    "source_chunk_id": r.get("source_chunk_id"),
                    "confidence": r.get("confidence"),
                    "updated_at": str(r.get("updated_at") or ""),
                })
                
        return {
            "nodes": list(nodes_dict.values()),
            "relationships": relationships
        }

    def get_all_documents_subgraph(
        self,
        limit: int = 300,
        document_ids: list[str] | None = None,
        entity_type: str | None = None,
    ) -> dict[str, Any]:
        """Retrieve a combined subgraph across all (or selected) documents.

        Marks nodes appearing in multiple documents as bridge entities (`is_bridge: True`).
        """
        where_clauses: list[str] = ["NOT coalesce(r.source_doc_id, '') IN $excluded"]
        params: dict[str, Any] = {"limit": limit, "excluded": revisions.excluded_ids()}

        if document_ids:
            where_clauses.append("r.source_doc_id IN $document_ids")
            params["document_ids"] = document_ids
        if entity_type:
            where_clauses.append("(s.type = $entity_type OR o.type = $entity_type)")
            params["entity_type"] = entity_type

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
        query = f"""
        MATCH (s:Entity)-[r]->(o:Entity)
        {where_sql}
        OPTIONAL MATCH (d:Document {{id: r.source_doc_id}})
        RETURN s, r, o, d.filename AS source_filename
        LIMIT $limit
        """

        nodes_dict: dict[str, dict[str, Any]] = {}
        node_docs: dict[str, set[str]] = {}
        relationships: list[dict[str, Any]] = []
        entity_types: set[str] = set()
        document_names: dict[str, str] = {}

        with self.client.get_session() as session:
            result = session.run(query, parameters=params)
            for record in result:
                s = dict(record["s"])
                o = dict(record["o"])
                r = record["r"]
                src_doc_id = r.get("source_doc_id")
                if src_doc_id and record.get("source_filename"):
                    document_names[src_doc_id] = record["source_filename"]

                for d in (s, o):
                    for k, v in d.items():
                        if hasattr(v, "iso_format"):
                            d[k] = v.iso_format()
                    if d.get("type"):
                        entity_types.add(d["type"])

                s_name = s["name"]
                o_name = o["name"]
                nodes_dict[s_name] = s
                nodes_dict[o_name] = o

                node_docs.setdefault(s_name, set())
                node_docs.setdefault(o_name, set())
                if src_doc_id:
                    node_docs[s_name].add(src_doc_id)
                    node_docs[o_name].add(src_doc_id)

                relationships.append({
                    "source": s_name,
                    "target": o_name,
                    "type": r.type,
                    "source_doc_id": src_doc_id,
                    "source_chunk_id": r.get("source_chunk_id"),
                    "confidence": r.get("confidence"),
                    "updated_at": str(r.get("updated_at") or ""),
                })

        # Different source documents can legitimately disagree. Surface multiple
        # values as a review signal, never automatically label one as false.
        variants: dict[tuple[str, str], dict[str, set[str]]] = {}
        for relationship in relationships:
            values = variants.setdefault((relationship["source"], relationship["type"]), {})
            values.setdefault(relationship["target"], set()).add(relationship.get("source_doc_id") or "")
        for relationship in relationships:
            values = variants[(relationship["source"], relationship["type"])]
            relationship["alternative_values"] = sorted(values) if len(values) > 1 and len(set().union(*values.values()) - {""}) > 1 else []
        bridge_count = 0
        for name, node in nodes_dict.items():
            docs_for_node = sorted(node_docs.get(name, set()))
            is_bridge = len(docs_for_node) > 1
            if is_bridge:
                bridge_count += 1
            node["source_doc_ids"] = docs_for_node
            node["is_bridge"] = is_bridge

        return {
            "nodes": list(nodes_dict.values()),
            "relationships": relationships,
            "entity_types": sorted(entity_types),
            "bridge_count": bridge_count,
            "document_names": document_names,
        }

    def delete_document(self, document_id: str) -> bool:
        """Delete a Document, its Chunks, its extracted relationships, and any orphaned Entities.

        Returns True if the document existed and was deleted, False otherwise.
        """
        with self.client.get_session() as session:
            exists_res = session.run(
                "MATCH (d:Document {id: $document_id}) RETURN d LIMIT 1",
                parameters={"document_id": document_id},
            ).single()
            if not exists_res:
                return False

            # Remove entity relationships sourced from this document
            session.run(
                """
                MATCH (:Entity)-[r]->(:Entity)
                WHERE r.source_doc_id = $document_id
                DELETE r
                """,
                parameters={"document_id": document_id},
            )

            # Delete document and its chunks (along with CONTAINS / MENTIONS edges)
            session.run(
                """
                MATCH (d:Document {id: $document_id})
                OPTIONAL MATCH (d)-[:CONTAINS]->(c:Chunk)
                DETACH DELETE c, d
                """,
                parameters={"document_id": document_id},
            )

            # Clean up orphaned Entity nodes with no remaining connections
            session.run(
                """
                MATCH (e:Entity)
                WHERE NOT (e)--()
                DELETE e
                """
            )
        logger.info("Deleted Neo4j document and graph data for %s", document_id)
        return True

    def clear_database(self) -> None:
        """DANGER: Delete all nodes and relationships. (For tests)"""
        query = "MATCH (n) DETACH DELETE n"
        with self.client.get_session() as session:
            session.run(query)
