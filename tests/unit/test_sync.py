"""
Tests — Storage Synchronizer
"""

from __future__ import annotations

import pytest
from unittest.mock import MagicMock

from backend.ingestion.sync import StorageSynchronizer
from backend.models.document import Document, DocumentChunk
from backend.models.triplet import Entity, ExtractionResult, Triplet


class TestStorageSynchronizer:
    def test_sync_upserts_both_repos(self) -> None:
        neo4j_mock = MagicMock()
        chroma_mock = MagicMock()
        
        sync = StorageSynchronizer(neo4j_repo=neo4j_mock, chroma_repo=chroma_mock)
        
        doc = Document(filename="test.txt", content="Some content")
        chunk = DocumentChunk(doc_id=doc.id, text="Some content", chunk_index=0, char_start=0, char_end=12)
        
        e1 = Entity(name="E1")
        e2 = Entity(name="E2")
        triplet = Triplet(subject=e1, predicate="RELATED_TO", object=e2)
        
        res = ExtractionResult(entities=[e1, e2], triplets=[triplet])
        
        sync.store_document(doc, [chunk], [res])
        
        neo4j_mock.upsert_triplet.assert_called_once_with(triplet)
        chroma_mock.upsert_chunks.assert_called_once()
        
        # Verify chroma args
        called_args, called_kwargs = chroma_mock.upsert_chunks.call_args
        assert called_args[0] == [chunk]
        assert "extracted_entities" in called_kwargs
        assert len(called_kwargs["extracted_entities"][0]) == 2
        
    def test_sync_mismatched_lengths_raises(self) -> None:
        neo4j_mock = MagicMock()
        chroma_mock = MagicMock()
        sync = StorageSynchronizer(neo4j_mock, chroma_mock)
        
        doc = Document(filename="test.txt")
        chunk = DocumentChunk(doc_id="1", text="text", chunk_index=0, char_start=0, char_end=4)
        
        with pytest.raises(ValueError, match="Mismatch"):
            sync.store_document(doc, [chunk], [])
