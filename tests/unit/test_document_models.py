"""
Tests — Document & DocumentChunk Pydantic Models
"""

from __future__ import annotations

import pytest

from backend.models.document import Document, DocumentChunk


class TestDocument:
    """Verify Document model validation and defaults."""

    def test_minimal_creation(self) -> None:
        doc = Document(filename="test.txt", content="Hello world")
        assert doc.filename == "test.txt"
        assert doc.content == "Hello world"
        assert doc.id  # UUID auto-generated
        assert doc.created_at is not None

    def test_file_type_inferred_from_filename(self) -> None:
        doc = Document(filename="paper.pdf")
        assert doc.file_type == "pdf"

    def test_file_type_inferred_md(self) -> None:
        doc = Document(filename="notes.md")
        assert doc.file_type == "md"

    def test_file_type_explicit_overrides(self) -> None:
        doc = Document(filename="paper.pdf", file_type="txt")
        assert doc.file_type == "txt"

    def test_file_type_default_txt(self) -> None:
        doc = Document(filename="noext")
        assert doc.file_type == "txt"

    def test_empty_filename_rejected(self) -> None:
        with pytest.raises(ValueError, match="filename must not be empty"):
            Document(filename="  ")

    def test_char_count(self) -> None:
        doc = Document(filename="t.txt", content="abc")
        assert doc.char_count == 3

    def test_metadata_defaults_empty(self) -> None:
        doc = Document(filename="t.txt")
        assert doc.metadata == {}

    def test_unique_ids(self) -> None:
        d1 = Document(filename="a.txt")
        d2 = Document(filename="b.txt")
        assert d1.id != d2.id


class TestDocumentChunk:
    """Verify DocumentChunk model validation."""

    def test_minimal_creation(self) -> None:
        chunk = DocumentChunk(doc_id="doc-1", text="Some text", chunk_index=0, char_start=0, char_end=9)
        assert chunk.text == "Some text"
        assert chunk.chunk_index == 0

    def test_empty_text_rejected(self) -> None:
        with pytest.raises(ValueError, match="chunk text must not be empty"):
            DocumentChunk(doc_id="d", text="   ", chunk_index=0, char_start=0, char_end=0)

    def test_negative_chunk_index_rejected(self) -> None:
        with pytest.raises(ValueError):
            DocumentChunk(doc_id="d", text="x", chunk_index=-1, char_start=0, char_end=1)

    def test_char_count(self) -> None:
        chunk = DocumentChunk(doc_id="d", text="hello", chunk_index=0, char_start=0, char_end=5)
        assert chunk.char_count == 5

    def test_unique_ids(self) -> None:
        c1 = DocumentChunk(doc_id="d", text="a", chunk_index=0, char_start=0, char_end=1)
        c2 = DocumentChunk(doc_id="d", text="b", chunk_index=1, char_start=1, char_end=2)
        assert c1.id != c2.id
