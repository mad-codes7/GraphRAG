"""
Unit tests for multi-turn conversational GraphRAG (chat_history support).
"""

from __future__ import annotations

from unittest.mock import MagicMock

from backend.config import Settings
from backend.generation.prompt_builder import PromptBuilder
from backend.generation.query_service import QueryService
from backend.models.generation import GeneratedAnswer
from backend.models.retrieval import ChatMessage, RetrievalQuery, Subgraph
from backend.models.triplet import Entity
from backend.retrieval.retriever import HybridRetriever


def test_prompt_builder_includes_recent_chat_history() -> None:
    history = [
        ChatMessage(role="user", content="Who founded AlphaCorp?"),
        ChatMessage(role="assistant", content="Alice founded AlphaCorp."),
    ]
    prompt = PromptBuilder.build("Where is it located?", "DOCUMENT EVIDENCE:\n...", chat_history=history)
    assert "CONVERSATION HISTORY" in prompt
    assert "USER: Who founded AlphaCorp?" in prompt
    assert "ASSISTANT: Alice founded AlphaCorp." in prompt
    assert "QUESTION:\nWhere is it located?" in prompt


def test_prompt_builder_omits_history_when_empty() -> None:
    prompt = PromptBuilder.build("Where is it located?", "DOCUMENT EVIDENCE:\n...", chat_history=[])
    assert "CONVERSATION HISTORY" not in prompt


def test_hybrid_retriever_extracts_entities_from_chat_history() -> None:
    settings = Settings()
    chroma_mock = MagicMock()
    chroma_mock.search_chunks.return_value = []

    neo4j_mock = MagicMock()
    neo4j_mock.get_entity_by_name.return_value = {"name": "AlphaCorp", "type": "ORG"}
    neo4j_mock.get_k_hop_neighborhood.return_value = []

    extractor_mock = MagicMock()
    # First call for follow-up question returns nothing; second call for chat_history returns AlphaCorp
    extractor_mock.extract.side_effect = [
        [],
        [Entity(name="AlphaCorp", type="ORG")],
    ]

    retriever = HybridRetriever(settings, chroma_mock, neo4j_mock, extractor_mock)
    query = RetrievalQuery(
        question="Where is it located?",
        chat_history=[
            ChatMessage(role="user", content="Tell me about AlphaCorp."),
            ChatMessage(role="assistant", content="AlphaCorp is an AI company."),
        ],
    )
    result = retriever.retrieve(query)

    assert len(result.seed_entities) == 1
    assert result.seed_entities[0].name == "AlphaCorp"


def test_query_service_passes_chat_history_to_prompt() -> None:
    settings = Settings()
    retriever_mock = MagicMock()
    retriever_mock.retrieve.return_value = MagicMock(chunks=[], paths=[], subgraph=Subgraph())

    llm_mock = MagicMock()
    llm_mock.generate_json.return_value = GeneratedAnswer(
        answer="this is irrelevant",
        claims=[],
    ).model_dump()

    service = QueryService(settings, retriever_mock, llm_mock)
    query = RetrievalQuery(
        question="Where is it located?",
        chat_history=[ChatMessage(role="user", content="Tell me about AlphaCorp.")],
    )
    resp = service.answer(query)

    assert resp.answer == "this is irrelevant"
    called_user_prompt = llm_mock.generate_json.call_args.args[0]
    assert "Tell me about AlphaCorp." in called_user_prompt
