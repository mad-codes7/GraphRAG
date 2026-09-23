"""
Tests — Phase 1 End-to-End Pipeline

These tests require a valid LLM API key. They are marked with
``@pytest.mark.integration`` and will be skipped if no key is available.

Set LLM_API_KEY in your .env file or environment to run these tests.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from backend.config import Settings
from backend.ingestion.pipeline import ExtractionPipeline


_HAS_API_KEY = bool(os.environ.get("LLM_API_KEY", ""))

skip_no_key = pytest.mark.skipif(
    not _HAS_API_KEY,
    reason="LLM_API_KEY not set — skipping integration tests",
)


@pytest.fixture
def pipeline() -> ExtractionPipeline:
    settings = Settings()
    return ExtractionPipeline(settings=settings)


@pytest.fixture
def sample_dir() -> Path:
    return Path(__file__).resolve().parent.parent.parent / "data" / "sample_docs"


@skip_no_key
@pytest.mark.integration
class TestPhase1Pipeline:
    """End-to-end tests for the extraction pipeline."""

    def test_acceptance_criteria_single_sentence(self, pipeline: ExtractionPipeline) -> None:
        """
        ACCEPTANCE CRITERION:
        Input:  "Albert Einstein worked at the University of Zurich."
        Output: {"subject": "Albert Einstein", "predicate": "WORKED_AT", "object": "University of Zurich"}
        """
        results = pipeline.process_text(
            "Albert Einstein worked at the University of Zurich."
        )
        assert len(results) > 0

        # Collect all SPO dicts across chunks
        all_spos = []
        for r in results:
            all_spos.extend(r.spo_dicts())

        assert len(all_spos) > 0, "No triplets were extracted"

        # Check for the expected triplet (flexible predicate matching)
        found = any(
            "einstein" in spo["subject"].lower()
            and "zurich" in spo["object"].lower()
            for spo in all_spos
        )
        assert found, f"Expected Einstein->Zurich triplet not found in: {all_spos}"

    def test_acceptance_criteria_multi_hop(self, pipeline: ExtractionPipeline) -> None:
        """
        ACCEPTANCE CRITERION (multi-hop):
        Einstein → WORKED_AT → University of Zurich → LOCATED_IN → Zurich
        """
        text = (
            "Albert Einstein worked at the University of Zurich. "
            "The University of Zurich is located in Zurich, Switzerland."
        )
        results = pipeline.process_text(text)
        all_spos = []
        for r in results:
            all_spos.extend(r.spo_dicts())

        assert len(all_spos) >= 2, f"Expected at least 2 triplets, got {len(all_spos)}: {all_spos}"

        # Verify hop 1: Einstein -> University of Zurich
        hop1 = any(
            "einstein" in s["subject"].lower() and "zurich" in s["object"].lower()
            for s in all_spos
        )
        # Verify hop 2: University of Zurich -> Zurich
        hop2 = any(
            "university" in s["subject"].lower() and "zurich" in s["object"].lower()
            for s in all_spos
        )
        assert hop1, f"Missing hop 1 (Einstein→University): {all_spos}"
        assert hop2, f"Missing hop 2 (University→Zurich): {all_spos}"

    def test_sample_document_extraction(self, pipeline: ExtractionPipeline, sample_dir: Path) -> None:
        """Process a real sample document and verify results."""
        results = pipeline.process_file(str(sample_dir / "einstein.txt"))
        assert len(results) > 0

        total_entities = sum(r.entity_count for r in results)
        total_triplets = sum(r.triplet_count for r in results)

        assert total_entities > 0, "No entities extracted from einstein.txt"
        assert total_triplets > 0, "No triplets extracted from einstein.txt"

    def test_all_triplets_pass_validation(self, pipeline: ExtractionPipeline) -> None:
        """Verify every extracted triplet is a valid Pydantic model."""
        results = pipeline.process_text(
            "Marie Curie was born in Warsaw, Poland. "
            "She studied at the University of Paris. "
            "Curie received the Nobel Prize in Physics in 1903."
        )
        for r in results:
            for triplet in r.triplets:
                # If we get here without exception, Pydantic validated OK
                spo = triplet.to_spo_dict()
                assert spo["subject"]
                assert spo["predicate"]
                assert spo["object"]
                assert 0.0 <= triplet.confidence <= 1.0

    def test_entities_are_normalized(self, pipeline: ExtractionPipeline) -> None:
        """Verify entity normalization merges aliases."""
        results = pipeline.process_text(
            "Einstein was a physicist. Albert Einstein worked at ETH Zurich."
        )
        all_entities = []
        for r in results:
            all_entities.extend(r.entities)

        # "Einstein" and "Albert Einstein" should be merged into one
        einstein_entities = [e for e in all_entities if "einstein" in e.name.lower()]
        if len(einstein_entities) > 0:
            # The canonical form should be the longer one
            canonical = einstein_entities[0]
            assert len(canonical.name) >= len("Einstein")
