"""
Tests — Entity Extractor Interface & LLM Client
"""

from __future__ import annotations

import pytest

from backend.ingestion.extractor import BaseEntityExtractor, LLMEntityExtractor
from backend.models.triplet import Entity
from backend.utils.llm_client import LLMClient


class TestBaseEntityExtractorInterface:
    """Verify that the abstract interface is properly defined."""

    def test_cannot_instantiate_base(self) -> None:
        with pytest.raises(TypeError):
            BaseEntityExtractor()  # type: ignore[abstract]

    def test_subclass_must_implement_extract(self) -> None:
        class BadExtractor(BaseEntityExtractor):
            pass

        with pytest.raises(TypeError):
            BadExtractor()  # type: ignore[abstract]

    def test_valid_subclass(self) -> None:
        class StubExtractor(BaseEntityExtractor):
            def extract(self, text: str) -> list[Entity]:
                return [Entity(name="Test", type="CONCEPT")]

        ext = StubExtractor()
        result = ext.extract("some text")
        assert len(result) == 1
        assert result[0].name == "Test"


class TestLLMClient:
    """Verify LLMClient configuration validation."""

    def test_empty_api_key_rejected(self) -> None:
        with pytest.raises(ValueError, match="API key is required"):
            LLMClient(provider="gemini", api_key="")

    def test_unsupported_provider_rejected(self) -> None:
        client = LLMClient(provider="gemini", api_key="fake-key")
        # Provider is accepted at init, error comes at generate time
        # Actually, let's test an invalid provider
        client_bad = LLMClient(provider="invalid", api_key="fake-key")
        with pytest.raises(ValueError, match="Unsupported LLM provider"):
            client_bad.generate("test")

    def test_json_parsing_plain(self) -> None:
        result = LLMClient._parse_json('[{"name": "test"}]')
        assert result == [{"name": "test"}]

    def test_json_parsing_code_fence(self) -> None:
        raw = '```json\n[{"name": "test"}]\n```'
        result = LLMClient._parse_json(raw)
        assert result == [{"name": "test"}]

    def test_json_parsing_invalid_raises(self) -> None:
        with pytest.raises(ValueError, match="Could not parse JSON"):
            LLMClient._parse_json("not json at all")


class TestLLMEntityExtractorUnit:
    """Unit tests for LLMEntityExtractor that don't call the real LLM."""

    def test_empty_text_returns_empty(self) -> None:
        # LLMEntityExtractor with a dummy client — extract("") should short-circuit
        client = LLMClient(provider="gemini", api_key="fake-key")
        extractor = LLMEntityExtractor(client)
        result = extractor.extract("")
        assert result == []

    def test_whitespace_text_returns_empty(self) -> None:
        client = LLMClient(provider="gemini", api_key="fake-key")
        extractor = LLMEntityExtractor(client)
        result = extractor.extract("   \n  ")
        assert result == []
