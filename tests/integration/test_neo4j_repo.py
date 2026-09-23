"""
Tests — Neo4j Integration

Skips automatically if Neo4j is unreachable.
"""

from __future__ import annotations

import pytest

from backend.config import Settings
from backend.models.triplet import Entity, Triplet
from backend.storage.neo4j_client import Neo4jClient
from backend.storage.neo4j_repo import Neo4jRepository


@pytest.fixture
def neo4j_client() -> Neo4jClient | None:
    settings = Settings()
    client = Neo4jClient(settings)
    if not client.verify_connection():
        return None
    return client


@pytest.fixture
def neo4j_repo(neo4j_client: Neo4jClient | None) -> Neo4jRepository | None:
    if neo4j_client is None:
        pytest.fail("Neo4j database is unreachable. Integration test requires Neo4j.")
    repo = Neo4jRepository(neo4j_client)
    repo.clear_database()
    yield repo
    repo.clear_database()
    neo4j_client.close()


class TestNeo4jIntegration:
    def test_upsert_entity_idempotent(self, neo4j_repo: Neo4jRepository | None) -> None:
        assert neo4j_repo is not None

        e1 = Entity(name="Einstein", type="PERSON", description="V1")
        neo4j_repo.upsert_entity(e1)
        
        res1 = neo4j_repo.get_entity_by_name("Einstein")
        assert res1 is not None
        assert res1["description"] == "V1"
        
        # Upsert with new description
        e2 = Entity(name="Einstein", type="PERSON", description="V2")
        neo4j_repo.upsert_entity(e2)
        
        res2 = neo4j_repo.get_entity_by_name("Einstein")
        assert res2 is not None
        assert res2["description"] == "V2"
        # Should be same node (MERGE logic)
        
        # Verify total nodes is 1
        with neo4j_repo.client.get_session() as session:
            count = session.run("MATCH (n:Entity) RETURN count(n) as c").single()["c"]
            assert count == 1

    def test_upsert_triplet_and_k_hop(self, neo4j_repo: Neo4jRepository | None) -> None:
        assert neo4j_repo is not None

        e1 = Entity(name="Albert Einstein", type="PERSON")
        e2 = Entity(name="University of Zurich", type="ORGANIZATION")
        e3 = Entity(name="Zurich", type="LOCATION")
        
        t1 = Triplet(subject=e1, predicate="WORKED_AT", object=e2)
        t2 = Triplet(subject=e2, predicate="LOCATED_IN", object=e3)
        
        neo4j_repo.upsert_triplet(t1)
        neo4j_repo.upsert_triplet(t2)
        
        # Test 1-hop
        paths_1 = neo4j_repo.get_k_hop_neighborhood("Albert Einstein", k=1)
        assert len(paths_1) == 1
        assert paths_1[0]["nodes"][-1]["name"] == "University of Zurich"
        
        # Test 2-hop
        paths_2 = neo4j_repo.get_k_hop_neighborhood("Albert Einstein", k=2)
        # Should return both UZH and Zurich (if we traverse from Einstein, it's 2 paths)
        assert len(paths_2) == 2
        endpoints = {p["nodes"][-1]["name"] for p in paths_2}
        
        # Verify 2-hop path reaches Zurich
        two_hop_path = next(p for p in paths_2 if p["path_length"] == 2)
        assert two_hop_path["nodes"][-1]["name"] == "Zurich"
        assert "University of Zurich" in endpoints
        assert "Zurich" in endpoints
