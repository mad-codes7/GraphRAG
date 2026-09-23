"""
Tests — Entity, Triplet & ExtractionResult Pydantic Models
"""

from __future__ import annotations

import pytest

from backend.models.triplet import Entity, ExtractionResult, Triplet


class TestEntity:
    """Verify Entity model validation and normalization."""

    def test_minimal_creation(self) -> None:
        e = Entity(name="Albert Einstein")
        assert e.name == "Albert Einstein"
        assert e.type == "UNKNOWN"
        assert e.id  # UUID generated

    def test_type_normalized_to_upper(self) -> None:
        e = Entity(name="Zurich", type="location")
        assert e.type == "LOCATION"

    def test_empty_name_rejected(self) -> None:
        with pytest.raises(ValueError, match="entity name must not be empty"):
            Entity(name="  ")

    def test_mentions_default_empty(self) -> None:
        e = Entity(name="Test")
        assert e.mentions == []

    def test_properties_default_empty(self) -> None:
        e = Entity(name="Test")
        assert e.properties == {}


class TestTriplet:
    """Verify Triplet validation and S-P-O output."""

    def _make_triplet(self, **overrides) -> Triplet:
        defaults = {
            "subject": Entity(name="Albert Einstein", type="PERSON"),
            "predicate": "WORKED_AT",
            "object": Entity(name="University of Zurich", type="ORGANIZATION"),
        }
        defaults.update(overrides)
        return Triplet(**defaults)

    def test_canonical_spo(self) -> None:
        t = self._make_triplet()
        spo = t.to_spo_dict()
        assert spo == {
            "subject": "Albert Einstein",
            "predicate": "WORKED_AT",
            "object": "University of Zurich",
        }

    def test_predicate_normalized_upper_snake(self) -> None:
        t = self._make_triplet(predicate="worked at")
        assert t.predicate == "WORKED_AT"

    def test_predicate_hyphens_converted(self) -> None:
        t = self._make_triplet(predicate="located-in")
        assert t.predicate == "LOCATED_IN"

    def test_empty_predicate_rejected(self) -> None:
        with pytest.raises(ValueError, match="predicate must not be empty"):
            self._make_triplet(predicate="  ")

    def test_confidence_default(self) -> None:
        t = self._make_triplet()
        assert t.confidence == 1.0

    def test_confidence_clamped_above_1(self) -> None:
        with pytest.raises(ValueError):
            self._make_triplet(confidence=1.5)

    def test_confidence_clamped_below_0(self) -> None:
        with pytest.raises(ValueError):
            self._make_triplet(confidence=-0.1)

    def test_source_fields_default_empty(self) -> None:
        t = self._make_triplet()
        assert t.source_chunk_id == ""
        assert t.source_doc_id == ""


class TestExtractionResult:
    """Verify ExtractionResult aggregation."""

    def test_empty_result(self) -> None:
        r = ExtractionResult()
        assert r.entity_count == 0
        assert r.triplet_count == 0
        assert r.spo_dicts() == []

    def test_with_entities_and_triplets(self) -> None:
        e1 = Entity(name="Einstein", type="PERSON")
        e2 = Entity(name="Zurich", type="LOCATION")
        t = Triplet(subject=e1, predicate="BORN_IN", object=e2)
        r = ExtractionResult(entities=[e1, e2], triplets=[t])
        assert r.entity_count == 2
        assert r.triplet_count == 1
        assert r.spo_dicts() == [{"subject": "Einstein", "predicate": "BORN_IN", "object": "Zurich"}]

    def test_extracted_at_populated(self) -> None:
        r = ExtractionResult()
        assert r.extracted_at is not None
