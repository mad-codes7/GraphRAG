import json
import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.config import Settings, get_settings
from backend.api.routes.retrieval import get_entity_extractor, get_hybrid_retriever
from backend.api.routes.query import get_llm_client
from backend.models.triplet import ExtractionResult, Entity, Triplet
from backend.models.document import DocumentChunk
from backend.models.generation import GeneratedAnswer, Claim
from backend.storage.neo4j_repo import Neo4jRepository
from backend.storage.chroma_repo import ChromaRepository


@pytest.fixture(scope="module")
def app():
    return create_app()

@pytest.fixture(scope="module")
def test_client(app):
    return TestClient(app)

@pytest.fixture(scope="module")
def chroma_repo(tmp_path_factory):
    # Use a fresh temporary directory for Chroma
    temp_dir = tmp_path_factory.mktemp("chroma")
    settings = Settings(embedding_provider="hashing", chroma_persist_dir=str(temp_dir))
    from backend.storage.chroma_client import ChromaClient
    client = ChromaClient(settings)
    repo = ChromaRepository(client)
    return repo

@pytest.fixture(scope="module")
def neo4j_repo():
    settings = Settings(embedding_provider="hashing")
    from backend.storage.neo4j_client import Neo4jClient
    client = Neo4jClient(settings)
    repo = Neo4jRepository(client)
    # The integration tests for neo4j likely just rely on unique data or clear_database if it exists
    if hasattr(repo, 'clear_database'):
        repo.clear_database()
    return repo

class DummyExtractor:
    def extract(self, text: str) -> list[Entity]:
        return []

def override_get_entity_extractor():
    return DummyExtractor()

class DummyLLMClient:
    def __init__(self, answer_to_return: GeneratedAnswer):
        self.answer_to_return = answer_to_return
        
    def generate_json(self, prompt: str, system_prompt: str = "") -> dict:
        return self.answer_to_return.model_dump()


def setup_einstein_data(neo4j_repo: Neo4jRepository, chroma_repo: ChromaRepository):
    c1 = DocumentChunk(
        doc_id="d1", chunk_index=0, char_start=0, char_end=50,
        text="Albert Einstein worked at the University of Zurich."
    )
    c2 = DocumentChunk(
        doc_id="d2", chunk_index=0, char_start=0, char_end=50,
        text="The University of Zurich is located in Zurich."
    )
    chroma_repo.upsert_chunks(
        [c1, c2], 
        [
            [{"name": "Albert Einstein", "type": "PERSON"}, {"name": "University of Zurich", "type": "ORG"}],
            [{"name": "University of Zurich", "type": "ORG"}, {"name": "Zurich", "type": "LOC"}]
        ]
    )

    e_ae = Entity(name="Albert Einstein", type="PERSON")
    e_uzh = Entity(name="University of Zurich", type="ORG")
    e_z = Entity(name="Zurich", type="LOC")

    neo4j_repo.upsert_triplet(Triplet(subject=e_ae, predicate="WORKED_AT", object=e_uzh))
    neo4j_repo.upsert_triplet(Triplet(subject=e_uzh, predicate="LOCATED_IN", object=e_z))


def test_query_no_hallucination(app, test_client, neo4j_repo: Neo4jRepository, chroma_repo: ChromaRepository):
    setup_einstein_data(neo4j_repo, chroma_repo)
    
    def override_get_settings():
        s = Settings()
        s.embedding_provider = "hashing"
        s.chroma_persist_dir = chroma_repo.client.settings.chroma_persist_dir
        return s
        
    def override_llm():
        ans = GeneratedAnswer(
            answer="The available evidence is insufficient to answer what Einstein's favorite programming language was.",
            claims=[]
        )
        return DummyLLMClient(ans)
        
    app.dependency_overrides[get_settings] = override_get_settings
    app.dependency_overrides[get_entity_extractor] = override_get_entity_extractor
    app.dependency_overrides[get_llm_client] = override_llm
    
    response = test_client.post(
        "/api/v1/query/answer",
        json={"question": "What was Einstein's favorite programming language?", "top_k": 3, "hops": 2}
    )
    
    assert response.status_code == 200
    data = response.json()
    assert "insufficient" in data["answer"].lower()
    assert len(data["claims"]) == 0
    # Must not fabricate evidence
    
def test_query_multi_hop_and_integrity(app, test_client, neo4j_repo: Neo4jRepository, chroma_repo: ChromaRepository):
    setup_einstein_data(neo4j_repo, chroma_repo)
    
    def override_get_settings():
        s = Settings()
        s.embedding_provider = "hashing"
        s.chroma_persist_dir = chroma_repo.client.settings.chroma_persist_dir
        return s
        
    def override_llm():
        # LLM correctly maps to Evidence IDs returned by ContextBuilder.
        ans = GeneratedAnswer(
            answer="Albert Einstein worked at the University of Zurich, which is located in Zurich.",
            claims=[
                Claim(text="Einstein worked at University of Zurich.", evidence_ids=["S1", "P1"]),
                Claim(text="University of Zurich is in Zurich.", evidence_ids=["S2", "P1"])
            ]
        )
        return DummyLLMClient(ans)
        
    app.dependency_overrides[get_settings] = override_get_settings
    app.dependency_overrides[get_entity_extractor] = override_get_entity_extractor
    app.dependency_overrides[get_llm_client] = override_llm
    
    response = test_client.post(
        "/api/v1/query/answer",
        json={"question": "Where did Einstein work and where is that place located?", "top_k": 3, "hops": 2}
    )
    
    assert response.status_code == 200
    data = response.json()
    
    assert data["query"] == "Where did Einstein work and where is that place located?"
    assert len(data["claims"]) == 2
    
    # Check Evidence Integrity Constraint
    source_ids = {s["source_id"] for s in data["sources"]}
    path_ids = {p["path_id"] for p in data["evidence_paths"]}
    
    for claim in data["claims"]:
        for eid in claim["evidence_ids"]:
            assert eid in source_ids or eid in path_ids, f"LLM referenced invalid evidence ID: {eid}"

def test_evidence_integrity_rejects_hallucinated_ids(app, test_client, neo4j_repo: Neo4jRepository, chroma_repo: ChromaRepository):
    setup_einstein_data(neo4j_repo, chroma_repo)
    
    def override_get_settings():
        s = Settings()
        s.embedding_provider = "hashing"
        s.chroma_persist_dir = chroma_repo.client.settings.chroma_persist_dir
        return s
        
    def override_llm():
        # LLM maliciously/hallucinates a source ID "S999"
        ans = GeneratedAnswer(
            answer="Einstein worked in Geneva.",
            claims=[
                Claim(text="Einstein worked in Geneva.", evidence_ids=["S999"])
            ]
        )
        return DummyLLMClient(ans)
        
    app.dependency_overrides[get_settings] = override_get_settings
    app.dependency_overrides[get_entity_extractor] = override_get_entity_extractor
    app.dependency_overrides[get_llm_client] = override_llm
    
    response = test_client.post(
        "/api/v1/query/answer",
        json={"question": "Where did Einstein work?", "top_k": 3, "hops": 2}
    )
    
    # Service should throw ValueError which maps to 422 HTTP exception
    assert response.status_code == 422
    assert "Hallucinated evidence ID" in response.json()["detail"]
