"""
Tests — Text Chunker
"""
from __future__ import annotations

import pytest

from backend.ingestion.chunker import TextChunker
from backend.models.document import Document


@pytest.fixture
def chunker() -> TextChunker:
    return TextChunker(
        chunk_size=200,
        chunk_overlap=50
    )


class TestTextChunker:

    # Test short text
    def test_short_text_single_chunk(self, chunker):

        chunks = chunker.chunk_text("Short text.", doc_id="d1")

        assert len(chunks) == 1
        assert chunks[0].text == "Short text."
        assert chunks[0].chunk_index == 0

    # Test empty text
    def test_empty_text_no_chunks(self, chunker):

        chunks = chunker.chunk_text("", doc_id="d1")

        assert chunks == []

    # Test whitespace-only text
    def test_whitespace_only_no_chunks(self, chunker):

        chunks = chunker.chunk_text("   \n\n  ", doc_id="d1")

        assert chunks == []

    # Test multiple chunk generation
    def test_multiple_chunks_created(self):

        chunker = TextChunker(
            chunk_size=100,
            chunk_overlap=20
        )

        text = "A" * 300
        chunks = chunker.chunk_text(text, doc_id="d1")

        assert len(chunks) > 1

    # Verify sequential chunk indices
    def test_chunk_indices_sequential(self, chunker):

        text = "word " * 200
        chunks = chunker.chunk_text(text, doc_id="d1")

        for index, chunk in enumerate(chunks):
            assert chunk.chunk_index == index

    # Verify document ID
    def test_doc_id_propagated(self, chunker):

        chunks = chunker.chunk_text(
            "Some text here.",
            doc_id="my-doc-id"
        )

        assert all(
            chunk.doc_id == "my-doc-id"
            for chunk in chunks
        )

    # Verify character offsets
    def test_char_offsets_valid(self, chunker):

        text = "word " * 200
        chunks = chunker.chunk_text(text, doc_id="d1")

        for chunk in chunks:

            assert chunk.char_start >= 0
            assert chunk.char_end > chunk.char_start
            assert chunk.char_end <= len(text)

    # Test complete document chunking
    def test_chunk_document_method(self):

        chunker = TextChunker(
            chunk_size=100,
            chunk_overlap=10
        )

        document = Document(
            filename="test.txt",
            content="Hello world. " * 50
        )

        chunks = chunker.chunk_document(document)

        assert len(chunks) > 0

        assert all(
            chunk.doc_id == document.id
            for chunk in chunks
        )

        assert all(
            "filename" in chunk.metadata
            for chunk in chunks
        )

    # Test invalid chunk size
    def test_invalid_chunk_size_rejected(self):

        with pytest.raises(
            ValueError,
            match="chunk_size must be >= 50"
        ):
            TextChunker(chunk_size=10)

    # Test negative overlap
    def test_negative_overlap_rejected(self):

        with pytest.raises(
            ValueError,
            match="chunk_overlap must be >= 0"
        ):
            TextChunker(
                chunk_size=100,
                chunk_overlap=-1
            )

    # Test overlap equal to chunk size
    def test_overlap_exceeds_size_rejected(self):

        with pytest.raises(
            ValueError,
            match="chunk_overlap must be less than chunk_size"
        ):
            TextChunker(
                chunk_size=100,
                chunk_overlap=100
            )

    # Test configurable chunk settings
    def test_configurable_sizes(self):

        chunker = TextChunker(
            chunk_size=50,
            chunk_overlap=10
        )

        assert chunker.chunk_size == 50
        assert chunker.chunk_overlap == 10