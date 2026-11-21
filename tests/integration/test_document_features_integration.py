"""
Integration tests for Document-Scoped Q&A and Document Deletion & Graph Cleanup
against real Neo4j and ChromaDB instances.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.dependencies import get_settings
from backend.main import create_app
from backend.models.document import DocumentChunk, DocumentMetadata
from backend.models.retrieval import RetrievalQuery
from backend.models.triplet import Entity, Triplet
from backend.retrieval.retriever import HybridRetriever
from backend.storage.chroma_client import ChromaClient
from backend.storage.chroma_repo import ChromaRepository
from backend.storage.neo4j_client import Neo4jClient
from backend.storage.neo4j_repo import Neo4jRepository


class DummyExtractor:
    def extract(self, text: str) -> list[Entity]:
        return []


@pytest.fixture(scope="module")
def integration_env(tmp_path_factory):
    temp_dir = tmp_path_factory.mktemp("chroma_doc_features")
    settings = Settings(
        embedding_provider="hashing",
        chroma_persist_dir=str(temp_dir),
    )
    neo4j_client = Neo4jClient(settings)
    neo4j_repo = Neo4jRepository(neo4j_client)
    neo4j_repo.clear_database()

    chroma_client = ChromaClient(settings)
    chroma_repo = ChromaRepository(chroma_client)

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    client = TestClient(app)

    yield settings, neo4j_repo, chroma_repo, client

    neo4j_repo.clear_database()
    chroma_repo.clear_collections()


def _seed_two_documents(neo4j_repo: Neo4jRepository, chroma_repo: ChromaRepository) -> None:
    neo4j_repo.clear_database()
    chroma_repo.clear_collections()

    # Document A
    neo4j_repo.upsert_document(
        DocumentMetadata(document_id="doc_a", filename="doc_a.pdf", status="completed").model_dump(mode="json")
    )
    c_a = DocumentChunk(
        id="chunk_a1",
        doc_id="doc_a",
        chunk_index=0,
        char_start=0,
        char_end=45,
        text="AlphaCorp was founded by Alice in Berlin.",
    )
    e_alice = Entity(name="Alice", type="PERSON")
    e_alpha = Entity(name="AlphaCorp", type="ORG")
    neo4j_repo.upsert_chunk(c_a.id, "doc_a", c_a.text, 0, 1, 1)
    neo4j_repo.upsert_triplet(
        Triplet(subject=e_alice, predicate="FOUNDED", object=e_alpha, source_doc_id="doc_a", source_chunk_id=c_a.id)
    )
    neo4j_repo.link_chunk_to_entity(c_a.id, "Alice", "PERSON")
    neo4j_repo.link_chunk_to_entity(c_a.id, "AlphaCorp", "ORG")

    # Document B
    neo4j_repo.upsert_document(
        DocumentMetadata(document_id="doc_b", filename="doc_b.pdf", status="completed").model_dump(mode="json")
    )
    c_b = DocumentChunk(
        id="chunk_b1",
        doc_id="doc_b",
        chunk_index=0,
        char_start=0,
        char_end=42,
        text="BetaCorp was founded by Bob in Tokyo.",
    )
    e_bob = Entity(name="Bob", type="PERSON")
    e_beta = Entity(name="BetaCorp", type="ORG")
    neo4j_repo.upsert_chunk(c_b.id, "doc_b", c_b.text, 0, 1, 1)
    neo4j_repo.upsert_triplet(
        Triplet(subject=e_bob, predicate="FOUNDED", object=e_beta, source_doc_id="doc_b", source_chunk_id=c_b.id)
    )
    neo4j_repo.link_chunk_to_entity(c_b.id, "Bob", "PERSON")
    neo4j_repo.link_chunk_to_entity(c_b.id, "BetaCorp", "ORG")

    chroma_repo.upsert_chunks(
        [c_a, c_b],
        [
            [{"name": "Alice", "type": "PERSON"}, {"name": "AlphaCorp", "type": "ORG"}],
            [{"name": "Bob", "type": "PERSON"}, {"name": "BetaCorp", "type": "ORG"}],
        ],
    )


def test_document_scoped_retrieval(integration_env) -> None:
    settings, neo4j_repo, chroma_repo, _ = integration_env
    _seed_two_documents(neo4j_repo, chroma_repo)

    retriever = HybridRetriever(settings, chroma_repo, neo4j_repo, DummyExtractor())

    # Scope to doc_a only
    res_a = retriever.retrieve(RetrievalQuery(question="Who founded a company?", top_k=5, hops=1, document_ids=["doc_a"]))
    assert len(res_a.chunks) >= 1
    assert all(c.document_id == "doc_a" for c in res_a.chunks)
    assert all(s.name in {"Alice", "AlphaCorp"} for s in res_a.seed_entities)

    # Scope to doc_b only
    res_b = retriever.retrieve(RetrievalQuery(question="Who founded a company?", top_k=5, hops=1, document_ids=["doc_b"]))
    assert len(res_b.chunks) >= 1
    assert all(c.document_id == "doc_b" for c in res_b.chunks)
    assert all(s.name in {"Bob", "BetaCorp"} for s in res_b.seed_entities)


def test_document_deletion_cleans_neo4j_and_chroma(integration_env) -> None:
    _, neo4j_repo, chroma_repo, client = integration_env
    _seed_two_documents(neo4j_repo, chroma_repo)

    # Delete doc_a via API
    resp = client.delete("/api/v1/documents/doc_a")
    assert resp.status_code == 200
    assert resp.json() == {"status": "deleted", "document_id": "doc_a"}

    # Verify doc_a is gone from Neo4j, while doc_b remains
    assert neo4j_repo.get_document_by_id("doc_a") is None
    assert neo4j_repo.get_document_by_id("doc_b") is not None

    # Orphaned entities from doc_a should be cleaned up, doc_b entities intact
    assert neo4j_repo.get_entity_by_name("Alice") is None
    assert neo4j_repo.get_entity_by_name("AlphaCorp") is None
    assert neo4j_repo.get_entity_by_name("Bob") is not None
    assert neo4j_repo.get_entity_by_name("BetaCorp") is not None

    # ChromaDB should no longer return doc_a chunks
    remaining_a = chroma_repo.search_chunks("AlphaCorp Alice", top_k=5, document_ids=["doc_a"])
    assert remaining_a == []
    remaining_b = chroma_repo.search_chunks("BetaCorp Bob", top_k=5, document_ids=["doc_b"])
    assert len(remaining_b) == 1

    # Deleting again returns 404
    resp_404 = client.delete("/api/v1/documents/doc_a")
    assert resp_404.status_code == 404


def test_combined_all_documents_graph_and_bridge_entities(integration_env) -> None:
    _, neo4j_repo, chroma_repo, client = integration_env
    _seed_two_documents(neo4j_repo, chroma_repo)

    # Add a shared bridge entity "Zurich" referenced by both doc_a and doc_b
    e_alpha = Entity(name="AlphaCorp", type="ORG")
    e_beta = Entity(name="BetaCorp", type="ORG")
    e_zurich = Entity(name="Zurich", type="LOC")
    neo4j_repo.upsert_triplet(
        Triplet(subject=e_alpha, predicate="LOCATED_IN", object=e_zurich, source_doc_id="doc_a", source_chunk_id="chunk_a1")
    )
    neo4j_repo.upsert_triplet(
        Triplet(subject=e_beta, predicate="LOCATED_IN", object=e_zurich, source_doc_id="doc_b", source_chunk_id="chunk_b1")
    )

    resp = client.get("/api/v1/documents/graph/all?limit=100")
    assert resp.status_code == 200
    data = resp.json()

    assert data["bridge_count"] >= 1
    zurich_nodes = [n for n in data["nodes"] if n["name"] == "Zurich"]
    assert len(zurich_nodes) == 1
    assert zurich_nodes[0]["is_bridge"] is True
    assert set(zurich_nodes[0]["source_doc_ids"]) == {"doc_a", "doc_b"}
    assert "LOC" in data["entity_types"]
    assert "ORG" in data["entity_types"]
