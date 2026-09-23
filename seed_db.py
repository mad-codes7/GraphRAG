import os
from backend.storage.chroma_client import ChromaClient
from backend.storage.chroma_repo import ChromaRepository
from backend.storage.neo4j_client import Neo4jClient
from backend.storage.neo4j_repo import Neo4jRepository
from backend.config import Settings
from backend.models.triplet import Entity, Triplet
from backend.models.document import DocumentChunk

def seed():
    os.environ["EMBEDDING_PROVIDER"] = "hashing"
    settings = Settings()
    
    # 1. Seed Chroma
    chroma_client = ChromaClient(settings)
    chroma_repo = ChromaRepository(chroma_client)
    
    if hasattr(chroma_repo, "clear_collections"):
        chroma_repo.clear_collections()
    
    c1 = DocumentChunk(
        id="chunk_d1_0", doc_id="d1", chunk_index=0, char_start=0, char_end=50,
        text="Albert Einstein worked at the University of Zurich."
    )
    c2 = DocumentChunk(
        id="chunk_d2_0", doc_id="d2", chunk_index=0, char_start=0, char_end=50,
        text="The University of Zurich is located in Zurich."
    )
    chroma_repo.upsert_chunks(
        [c1, c2], 
        [
            [{"name": "Albert Einstein", "type": "PERSON"}, {"name": "University of Zurich", "type": "ORG"}],
            [{"name": "University of Zurich", "type": "ORG"}, {"name": "Zurich", "type": "LOC"}]
        ]
    )
    
    # 2. Seed Neo4j
    neo4j_client = Neo4jClient(settings)
    neo4j_repo = Neo4jRepository(neo4j_client)
    
    if hasattr(neo4j_repo, "clear_database"):
        neo4j_repo.clear_database()
        
    e_ae = Entity(name="Albert Einstein", type="PERSON")
    e_uzh = Entity(name="University of Zurich", type="ORG")
    e_z = Entity(name="Zurich", type="LOC")

    neo4j_repo.upsert_triplet(Triplet(subject=e_ae, predicate="WORKED_AT", object=e_uzh))
    neo4j_repo.upsert_triplet(Triplet(subject=e_uzh, predicate="LOCATED_IN", object=e_z))
    
    print("Database seeded successfully with hashing provider!")

if __name__ == "__main__":
    seed()
