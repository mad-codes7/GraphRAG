"""
Tests — Relation Extractor Interface
"""

from __future__ import annotations

import pytest

from backend.ingestion.relation_extractor import BaseRelationExtractor, LLMRelationExtractor
from backend.models.triplet import Entity, Triplet
from backend.utils.llm_client import LLMClient


class TestBaseRelationExtractorInterface:
    """Verify that the abstract interface is properly defined."""

    def test_cannot_instantiate_base(self) -> None:
        with pytest.raises(TypeError):
            BaseRelationExtractor()  # type: ignore[abstract]

    def test_valid_subclass(self) -> None:
        class StubRelExtractor(BaseRelationExtractor):
            def extract(self, text: str, entities: list[Entity]) -> list[Triplet]:
                if len(entities) >= 2:
                    return [
                        Triplet(
                            subject=entities[0],
                            predicate="RELATED_TO",
                            object=entities[1],
                        )
                    ]
                return []

        ext = StubRelExtractor()
        e1 = Entity(name="A", type="CONCEPT")
        e2 = Entity(name="B", type="CONCEPT")
        result = ext.extract("A relates to B", [e1, e2])
        assert len(result) == 1
        assert result[0].predicate == "RELATED_TO"


class TestLLMRelationExtractorUnit:
    """Unit tests that don't call the real LLM."""

    def test_empty_text_returns_empty(self) -> None:
        client = LLMClient(provider="gemini", api_key="fake-key")
        extractor = LLMRelationExtractor(client)
        result = extractor.extract("", [Entity(name="X")])
        assert result == []

    def test_no_entities_returns_empty(self) -> None:
        client = LLMClient(provider="gemini", api_key="fake-key")
        extractor = LLMRelationExtractor(client)
        result = extractor.extract("Some text here.", [])
        assert result == []

    def test_fuzzy_match_finds_substring(self) -> None:
        entity_map = {
            "albert einstein": Entity(name="Albert Einstein", type="PERSON"),
            "university of zurich": Entity(name="University of Zurich", type="ORGANIZATION"),
        }
        result = LLMRelationExtractor._fuzzy_match("Einstein", entity_map)
        assert result is not None
        assert result.name == "Albert Einstein"

    def test_fuzzy_match_returns_none_for_no_match(self) -> None:
        entity_map = {
            "albert einstein": Entity(name="Albert Einstein", type="PERSON"),
        }
        result = LLMRelationExtractor._fuzzy_match("Turing", entity_map)
        assert result is None
