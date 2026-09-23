"""
Tests — Text Utilities
"""

from __future__ import annotations

from backend.utils.text import clean_text, truncate


class TestCleanText:
    """Verify text cleaning and normalization."""

    def test_collapses_whitespace(self) -> None:
        assert clean_text("hello    world") == "hello world"

    def test_strips_leading_trailing(self) -> None:
        assert clean_text("  hello  ") == "hello"

    def test_preserves_single_newlines(self) -> None:
        result = clean_text("line1\nline2")
        assert "line1\nline2" == result

    def test_collapses_multiple_blank_lines(self) -> None:
        result = clean_text("a\n\n\n\n\nb")
        assert result == "a\n\nb"

    def test_removes_control_characters(self) -> None:
        result = clean_text("hello\x00world")
        assert "\x00" not in result

    def test_empty_string(self) -> None:
        assert clean_text("") == ""


class TestTruncate:
    """Verify string truncation."""

    def test_short_string_unchanged(self) -> None:
        assert truncate("hello", 10) == "hello"

    def test_exact_length_unchanged(self) -> None:
        assert truncate("hello", 5) == "hello"

    def test_long_string_truncated(self) -> None:
        result = truncate("hello world", 8)
        assert len(result) == 8
        assert result.endswith("…")

    def test_truncate_default_max(self) -> None:
        short = "abc"
        assert truncate(short) == short
