"""
Tests — Hybrid Retrieval Logic
"""

from __future__ import annotations

import pytest
from unittest.mock import MagicMock

from backend.config import Settings
from backend.models.retrieval import RetrievalQuery
from backend.retrieval.retriever import HybridRetriever, BasicSubgraphPruner


class TestBasicSubgraphPruner:
    def test_pruning_respects_limits(self) -> None:
        pruner = BasicSubgraphPruner(max_nodes=1, max_relationships=10)
        
        # Two paths that have different nodes
        p1 = MagicMock(hops=1, nodes=[MagicMock(name="A")], relationships=["R1"])
        p2 = MagicMock(hops=1, nodes=[MagicMock(name="B")], relationships=["R2"])
        
        pruned = pruner.prune([p1, p2])
        assert len(pruned) == 1
        assert pruned[0] == p1


class TestHybridRetriever:
    def test_retrieve_pipeline(self) -> None:
        settings = Settings()
        
        chroma_mock = MagicMock()
        chroma_mock.search_chunks.return_value = [
            {
                "id": "c1",
                "document": "Einstein worked at UZH.",
                "metadata": {"entities": '[{"name": "Einstein", "type": "PERSON"}]'}
            }
        ]
        
        neo4j_mock = MagicMock()
        neo4j_mock.get_entity_by_name.return_value = {"name": "Albert Einstein", "type": "PERSON"}
        neo4j_mock.get_k_hop_neighborhood.return_value = [
            {
                "nodes": [
                    {"name": "Albert Einstein", "type": "PERSON"},
                    {"name": "University of Zurich", "type": "ORG"}
                ],
                "relationships": [{"type": "WORKED_AT", "source": "Albert Einstein", "target": "University of Zurich"}],
                "path_length": 1
            }
        ]
        
        extractor_mock = MagicMock()
        extractor_mock.extract.return_value = MagicMock(entities=[])
        
        retriever = HybridRetriever(settings, chroma_mock, neo4j_mock, extractor_mock)
        query = RetrievalQuery(question="Where did Einstein work?", top_k=5, hops=2)
        
        result = retriever.retrieve(query)
        
        assert result.query.question == query.question
        
        assert len(result.chunks) == 1
        assert result.chunks[0].text == "Einstein worked at UZH."
        
        assert len(result.seed_entities) == 1
        assert result.seed_entities[0].name == "Albert Einstein"
        
        assert len(result.paths) == 1
        assert result.paths[0].hops == 1
        assert len(result.paths[0].nodes) == 2
        assert result.paths[0].nodes[0].name == "Albert Einstein"
        
        assert result.trace.paths_found == 1
        assert result.trace.paths_returned == 1
