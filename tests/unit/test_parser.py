"""
Tests — File Parser
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from backend.ingestion.parser import FileParser


@pytest.fixture
def parser() -> FileParser:
    return FileParser()


@pytest.fixture
def sample_dir() -> Path:
    return Path(__file__).resolve().parent.parent.parent / "data" / "sample_docs"


class TestFileParser:
    """Verify file parsing for supported formats."""

    def test_parse_txt_file(self, parser: FileParser, sample_dir: Path) -> None:
        doc = parser.parse(sample_dir / "einstein.txt")
        assert doc.filename == "einstein.txt"
        assert doc.file_type == "txt"
        assert "Einstein" in doc.content
        assert doc.char_count > 100

    def test_parse_md_file(self, parser: FileParser, tmp_path: Path) -> None:
        md_file = tmp_path / "test.md"
        md_file.write_text("# Header\n\nSome **bold** text.", encoding="utf-8")
        doc = parser.parse(md_file)
        assert doc.file_type == "md"
        assert "Header" in doc.content

    def test_file_not_found_raises(self, parser: FileParser) -> None:
        with pytest.raises(FileNotFoundError):
            parser.parse("/nonexistent/file.txt")

    def test_unsupported_extension_raises(self, parser: FileParser, tmp_path: Path) -> None:
        bad = tmp_path / "data.csv"
        bad.write_text("a,b,c", encoding="utf-8")
        with pytest.raises(ValueError, match="Unsupported file type"):
            parser.parse(bad)

    def test_directory_raises(self, parser: FileParser, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="Not a file"):
            parser.parse(tmp_path)

    def test_document_has_metadata(self, parser: FileParser, sample_dir: Path) -> None:
        doc = parser.parse(sample_dir / "einstein.txt")
        assert "source_path" in doc.metadata
        assert "original_size_bytes" in doc.metadata

    def test_parse_directory(self, parser: FileParser, sample_dir: Path) -> None:
        docs = parser.parse_directory(sample_dir)
        filenames = {d.filename for d in docs}
        assert "einstein.txt" in filenames
        assert "turing.txt" in filenames
        assert "institutions.txt" in filenames
        assert len(docs) >= 3

    def test_parse_directory_not_a_dir_raises(self, parser: FileParser, sample_dir: Path) -> None:
        with pytest.raises(NotADirectoryError):
            parser.parse_directory(sample_dir / "einstein.txt")

    def test_content_is_cleaned(self, parser: FileParser, tmp_path: Path) -> None:
        f = tmp_path / "dirty.txt"
        f.write_text("hello    world\n\n\n\n\nend", encoding="utf-8")
        doc = parser.parse(f)
        assert "    " not in doc.content  # whitespace collapsed
        assert "\n\n\n" not in doc.content  # blank lines collapsed
