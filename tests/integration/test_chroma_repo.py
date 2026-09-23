"""
Tests — ChromaDB Integration
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.config import Settings
from backend.models.document import DocumentChunk
from backend.storage.chroma_client import ChromaClient
from backend.storage.chroma_repo import ChromaRepository


@pytest.fixture
def chroma_repo(tmp_path: Path) -> ChromaRepository:
    """Setup a ChromaRepo with an offline Hashing embedding function."""
    settings = Settings()
    # Override settings for tests
    settings.chroma_persist_dir = str(tmp_path / "chromadb")
    settings.embedding_provider = "hashing"
    settings.embedding_model = "test-hash"
    
    client = ChromaClient(settings)
    repo = ChromaRepository(client)
    yield repo
    repo.clear_collections()


class TestChromaIntegration:
    def test_upsert_and_search_chunk(self, chroma_repo: ChromaRepository) -> None:
        chunk = DocumentChunk(
            doc_id="doc1",
            text="Einstein worked at the University of Zurich.",
            chunk_index=0,
            char_start=0,
            char_end=44,
            metadata={"source_file": "einstein.txt"}
        )
        
        entities = [{"name": "Einstein", "type": "PERSON"}]
        
        chroma_repo.upsert_chunks([chunk], extracted_entities=[entities])
        
        # Searching for something similar (with hashing it's exact match or random, 
        # so we search the exact text to ensure retrieval).
        # Actually, our hashing embedder assigns vectors based on hash. 
        # So exact string search will match perfectly.
        results = chroma_repo.search_chunks("Einstein worked at the University of Zurich.", top_k=1)
        
        assert len(results) == 1
        assert results[0]["id"] == chunk.id
        assert results[0]["document"] == chunk.text
        assert results[0]["metadata"]["doc_id"] == "doc1"
        assert results[0]["metadata"]["source_file"] == "einstein.txt"
        
        # Verify entities serialized correctly
        meta_entities = json.loads(results[0]["metadata"]["entities"])
        assert len(meta_entities) == 1
        assert meta_entities[0]["name"] == "Einstein"

    def test_empty_search_returns_empty(self, chroma_repo: ChromaRepository) -> None:
        results = chroma_repo.search_chunks("   ")
        assert results == []

    def test_empty_upsert_noop(self, chroma_repo: ChromaRepository) -> None:
        # Should not crash
        chroma_repo.upsert_chunks([])
