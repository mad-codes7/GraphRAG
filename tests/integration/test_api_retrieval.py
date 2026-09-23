"""
Tests — API Retrieval Integration
"""

from __future__ import annotations

import json
from fastapi.testclient import TestClient
import pytest

from backend.main import app
from backend.config import Settings
from backend.storage.chroma_client import ChromaClient
from backend.storage.chroma_repo import ChromaRepository
from backend.storage.neo4j_client import Neo4jClient
from backend.storage.neo4j_repo import Neo4jRepository
from backend.models.document import DocumentChunk
from backend.models.triplet import Entity, Triplet


@pytest.fixture(scope="module")
def settings() -> Settings:
    s = Settings()
    s.embedding_provider = "hashing"
    return s


@pytest.fixture(scope="module")
def neo4j_repo(settings: Settings) -> Neo4jRepository | None:
    client = Neo4jClient(settings)
    if not client.verify_connection():
        yield None
        return
    repo = Neo4jRepository(client)
    repo.clear_database()
    yield repo
    repo.clear_database()
    client.close()


@pytest.fixture(scope="module")
def chroma_repo(settings: Settings, tmp_path_factory) -> ChromaRepository:
    settings.chroma_persist_dir = str(tmp_path_factory.mktemp("chroma"))
    client = ChromaClient(settings)
    repo = ChromaRepository(client)
    yield repo
    repo.clear_collections()


class TestAPIRetrievalIntegration:
    def test_full_hybrid_retrieval_acceptance(
        self,
        neo4j_repo: Neo4jRepository | None,
        chroma_repo: ChromaRepository,
    ) -> None:
        """Tests the exact acceptance criteria against real databases."""
        assert neo4j_repo is not None

        # 1. Setup Deterministic Data
        # Document 1: "Albert Einstein worked at the University of Zurich."
        # Document 2: "The University of Zurich is located in Zurich."
        # Document 3: "Zurich is located in Switzerland."
        
        c1 = DocumentChunk(
            doc_id="d1", chunk_index=0, char_start=0, char_end=50,
            text="Albert Einstein worked at the University of Zurich."
        )
        c2 = DocumentChunk(
            doc_id="d2", chunk_index=0, char_start=0, char_end=50,
            text="The University of Zurich is located in Zurich."
        )
        c3 = DocumentChunk(
            doc_id="d3", chunk_index=0, char_start=0, char_end=50,
            text="Zurich is located in Switzerland."
        )
        
        entities_c1 = [{"name": "Albert Einstein", "type": "PERSON"}, {"name": "University of Zurich", "type": "ORG"}]
        entities_c2 = [{"name": "University of Zurich", "type": "ORG"}, {"name": "Zurich", "type": "LOC"}]
        entities_c3 = [{"name": "Zurich", "type": "LOC"}, {"name": "Switzerland", "type": "LOC"}]
        
        chroma_repo.upsert_chunks([c1, c2, c3], [entities_c1, entities_c2, entities_c3])
        
        # Graph Data
        e_ae = Entity(name="Albert Einstein", type="PERSON")
        e_uzh = Entity(name="University of Zurich", type="ORG")
        e_z = Entity(name="Zurich", type="LOC")
        e_s = Entity(name="Switzerland", type="LOC")
        
        t1 = Triplet(subject=e_ae, predicate="WORKED_AT", object=e_uzh)
        t2 = Triplet(subject=e_uzh, predicate="LOCATED_IN", object=e_z)
        t3 = Triplet(subject=e_z, predicate="LOCATED_IN", object=e_s)
        
        neo4j_repo.upsert_triplet(t1)
        neo4j_repo.upsert_triplet(t2)
        neo4j_repo.upsert_triplet(t3)
        
        # 2. Call API
        from backend.config import get_settings
        from backend.api.routes.retrieval import get_entity_extractor
        from backend.models.triplet import ExtractionResult
        
        # We need a hashing-based settings config for offline tests
        def override_get_settings():
            s = Settings()
            s.embedding_provider = "hashing"
            s.chroma_persist_dir = chroma_repo.client.settings.chroma_persist_dir
            return s
            
        class DummyExtractor:
            def extract(self, text: str) -> list[Entity]:
                return []
                
        def override_get_entity_extractor():
            return DummyExtractor()
            
        app.dependency_overrides[get_settings] = override_get_settings
        app.dependency_overrides[get_entity_extractor] = override_get_entity_extractor
        
        try:
            client = TestClient(app)
            
            # Use a deterministic hashing equivalent string matching
            query = "Albert Einstein worked at the University of Zurich."
            response = client.post(
                "/api/v1/query/retrieve",
                json={
                    "question": query,
                    "top_k": 3,
                    "hops": 2
                }
            )
            
            assert response.status_code == 200
            data = response.json()
            
            # 3. Verify Result Shape
            assert data["query"]["question"] == query
            assert len(data["chunks"]) > 0
            assert len(data["seed_entities"]) > 0
            assert len(data["paths"]) > 0
            
            # Verify specific path (hops=2 should find UZH and Zurich)
            found_uzh = False
            found_zurich = False
            
            for path in data["paths"]:
                for node in path["nodes"]:
                    if node["name"] == "University of Zurich":
                        found_uzh = True
                    if node["name"] == "Zurich":
                        found_zurich = True
                        
            assert found_uzh, "Path to University of Zurich not found"
            assert found_zurich, "Path to Zurich not found (2-hop traversal failed)"
        finally:
            app.dependency_overrides.clear()

    def test_generalization_scenario(
        self,
        neo4j_repo: Neo4jRepository | None,
        chroma_repo: ChromaRepository,
    ) -> None:
        """Tests an unrelated dataset to ensure no hard-coded specific answers."""
        assert neo4j_repo is not None

        # Data: Person A -> WORKED_AT -> Organization B -> LOCATED_IN -> City C
        c1 = DocumentChunk(
            doc_id="g1", chunk_index=0, char_start=0, char_end=50,
            text="Alice worked at TechCorp."
        )
        c2 = DocumentChunk(
            doc_id="g2", chunk_index=0, char_start=0, char_end=50,
            text="TechCorp is located in Berlin."
        )
        
        entities_c1 = [{"name": "Alice", "type": "PERSON"}, {"name": "TechCorp", "type": "ORG"}]
        entities_c2 = [{"name": "TechCorp", "type": "ORG"}, {"name": "Berlin", "type": "LOC"}]
        
        chroma_repo.upsert_chunks([c1, c2], [entities_c1, entities_c2])
        
        e_a = Entity(name="Alice", type="PERSON")
        e_b = Entity(name="TechCorp", type="ORG")
        e_c = Entity(name="Berlin", type="LOC")
        
        neo4j_repo.upsert_triplet(Triplet(subject=e_a, predicate="WORKED_AT", object=e_b))
        neo4j_repo.upsert_triplet(Triplet(subject=e_b, predicate="LOCATED_IN", object=e_c))
        
        from backend.config import get_settings
        from backend.api.routes.retrieval import get_entity_extractor
        from backend.models.triplet import ExtractionResult
        
        def override_get_settings():
            s = Settings()
            s.embedding_provider = "hashing"
            s.chroma_persist_dir = chroma_repo.client.settings.chroma_persist_dir
            return s
            
        class DummyExtractor:
            def extract(self, text: str) -> list[Entity]:
                return []
                
        def override_get_entity_extractor():
            return DummyExtractor()
            
        app.dependency_overrides[get_settings] = override_get_settings
        app.dependency_overrides[get_entity_extractor] = override_get_entity_extractor
        
        try:
            client = TestClient(app)
            
            query = "Where did Alice work and where is it located?"
            response = client.post(
                "/api/v1/query/retrieve",
                json={
                    "question": query,
                    "top_k": 3,
                    "hops": 2
                }
            )
            
            assert response.status_code == 200
            data = response.json()
            
            assert data["query"]["question"] == query
            assert len(data["seed_entities"]) > 0
            
            found_techcorp = False
            found_berlin = False
            for path in data["paths"]:
                for node in path["nodes"]:
                    if node["name"] == "TechCorp":
                        found_techcorp = True
                    if node["name"] == "Berlin":
                        found_berlin = True
                        
            assert found_techcorp, "Path to TechCorp not found"
            assert found_berlin, "Path to Berlin not found"
        finally:
            app.dependency_overrides.clear()
