"""
Tests — Text Chunker
"""

from __future__ import annotations

import pytest

from backend.ingestion.chunker import TextChunker
from backend.models.document import Document


@pytest.fixture
def chunker() -> TextChunker:
    return TextChunker(chunk_size=200, chunk_overlap=50)


class TestTextChunker:
    """Verify text chunking behaviour."""

    def test_short_text_single_chunk(self, chunker: TextChunker) -> None:
        chunks = chunker.chunk_text("Short text.", doc_id="d1")
        assert len(chunks) == 1
        assert chunks[0].text == "Short text."
        assert chunks[0].chunk_index == 0

    def test_empty_text_no_chunks(self, chunker: TextChunker) -> None:
        chunks = chunker.chunk_text("", doc_id="d1")
        assert chunks == []

    def test_whitespace_only_no_chunks(self, chunker: TextChunker) -> None:
        chunks = chunker.chunk_text("   \n\n  ", doc_id="d1")
        assert chunks == []

    def test_multiple_chunks_created(self) -> None:
        chunker = TextChunker(chunk_size=100, chunk_overlap=20)
        text = "A" * 300  # 300 chars → should produce multiple chunks
        chunks = chunker.chunk_text(text, doc_id="d1")
        assert len(chunks) > 1

    def test_chunk_indices_sequential(self, chunker: TextChunker) -> None:
        text = "word " * 200  # ~1000 chars
        chunks = chunker.chunk_text(text, doc_id="d1")
        for i, chunk in enumerate(chunks):
            assert chunk.chunk_index == i

    def test_doc_id_propagated(self, chunker: TextChunker) -> None:
        chunks = chunker.chunk_text("Some text here.", doc_id="my-doc-id")
        assert all(c.doc_id == "my-doc-id" for c in chunks)

    def test_char_offsets_valid(self, chunker: TextChunker) -> None:
        text = "word " * 200
        chunks = chunker.chunk_text(text, doc_id="d1")
        for chunk in chunks:
            assert chunk.char_start >= 0
            assert chunk.char_end > chunk.char_start
            assert chunk.char_end <= len(text)

    def test_chunk_document_method(self) -> None:
        chunker = TextChunker(chunk_size=100, chunk_overlap=10)
        doc = Document(filename="test.txt", content="Hello world. " * 50)
        chunks = chunker.chunk_document(doc)
        assert len(chunks) > 0
        assert all(c.doc_id == doc.id for c in chunks)
        assert all("filename" in c.metadata for c in chunks)

    def test_invalid_chunk_size_rejected(self) -> None:
        with pytest.raises(ValueError, match="chunk_size must be >= 50"):
            TextChunker(chunk_size=10)

    def test_negative_overlap_rejected(self) -> None:
        with pytest.raises(ValueError, match="chunk_overlap must be >= 0"):
            TextChunker(chunk_size=100, chunk_overlap=-1)

    def test_overlap_exceeds_size_rejected(self) -> None:
        with pytest.raises(ValueError, match="chunk_overlap must be less than chunk_size"):
            TextChunker(chunk_size=100, chunk_overlap=100)

    def test_configurable_sizes(self) -> None:
        chunker = TextChunker(chunk_size=50, chunk_overlap=10)
        assert chunker.chunk_size == 50
        assert chunker.chunk_overlap == 10
