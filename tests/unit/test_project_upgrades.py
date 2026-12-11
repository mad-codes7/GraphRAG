"""Offline regression coverage for hybrid retrieval, revisions, caches and provenance."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.generation.context_builder import ContextBuilder
from backend.generation.query_service import QueryService
from backend.ingestion.extraction_cache import extract_cached
from backend.models.document import DocumentChunk
from backend.models.retrieval import ChatMessage, GraphPath, RetrievalChunk, RetrievalQuery, Subgraph
from backend.models.triplet import Entity, ExtractionResult, Triplet
from backend.retrieval.ranking import bm25, contextual_question, fuse
from backend.storage.chroma_repo import ChromaRepository
from backend.storage.revisions import RevisionStore, revisions
from backend.utils.cache import ResultCache


def documents():
    return [
        {"id": "difficulty", "document": "The final round has increased difficulty.", "metadata": {"doc_id": "book"}},
        {"id": "other", "document": "Lunch and snacks are provided.", "metadata": {"doc_id": "other"}},
    ]


def test_bm25_finds_exact_terms_and_fusion_deduplicates():
    lexical = bm25("increased difficulty", documents())
    assert lexical[0]["id"] == "difficulty"
    result = fuse(documents()[::-1], lexical, 2)
    assert result[0]["id"] == "difficulty"
    assert len({item["id"] for item in result}) == 2
    assert result[0]["metadata"]["retrieval_ranks"] == {"vector": 2, "keyword": 1}


def test_followup_rewrite_uses_user_context_not_generated_facts():
    history = [ChatMessage(role="user", content="WCPC 2026"), ChatMessage(role="assistant", content="An unverified assistant statement.")]
    text = contextual_question("What is its difficulty?", history)
    assert "WCPC 2026" in text and "unverified" not in text
    assert contextual_question("An explicit longer question about another completely unrelated topic now", history).startswith("An explicit")


def test_keyword_search_respects_scope_and_publication(tmp_path):
    collection = MagicMock()
    collection.count.return_value = 2
    collection.get.return_value = {"ids": [item["id"] for item in documents()], "documents": [item["document"] for item in documents()], "metadatas": [item["metadata"] for item in documents()]}
    client = MagicMock()
    client.get_chunks_collection.return_value = collection
    repository = ChromaRepository(client)
    assert repository.keyword_search_chunks("difficulty", document_ids=["other"]) == []
    assert repository.keyword_search_chunks("difficulty")[0]["id"] == "difficulty"
    revisions.register("new_book", "book.pdf", "book")
    revisions.publish("new_book")
    assert repository.keyword_search_chunks("difficulty") == []


def test_vector_failure_falls_back_to_keywords():
    client = MagicMock()
    repository = ChromaRepository(client)
    with patch.object(repository, "search_chunks", side_effect=RuntimeError("embedding unavailable")), \
         patch.object(repository, "keyword_search_chunks", return_value=documents()[:1]):
        assert repository.hybrid_search_chunks("difficulty")[0]["id"] == "difficulty"


def test_revision_publication_is_atomic_and_history_retained():
    revisions.register("v2", "book.pdf", "v1")
    assert revisions.excluded_ids() == ["v2"]
    assert next(item for item in revisions.history("v1") if item["document_id"] == "v1")["active"] == 1
    revisions.publish("v2")
    assert revisions.excluded_ids() == ["v1"]
    assert len(revisions.history("v2")) == 2
    assert RevisionStore(revisions.path).history("v2")[0]["active"] == 1


def test_failed_revision_leaves_previous_version_searchable():
    revisions.register("v2", "book.pdf", "v1")
    revisions.mark("v2", "failed")
    assert "v2" in revisions.excluded_ids() and "v1" not in revisions.excluded_ids()
    assert revisions.pending() == []


def test_duplicate_worker_completion_cannot_restore_an_old_revision():
    revisions.register("v2", "book.pdf", "v1"); revisions.publish("v2")
    revisions.register("v3", "book.pdf", "v2"); revisions.publish("v3")
    revisions.publish("v2")
    assert "v3" not in revisions.excluded_ids() and "v2" in revisions.excluded_ids()


def test_parallel_replacement_and_stale_predecessor_are_rejected():
    revisions.register("v2", "book.pdf", "v1")
    with pytest.raises(ValueError, match="already processing"):
        revisions.register("v3", "book.pdf", "v1")
    revisions.publish("v2")
    with pytest.raises(ValueError, match="current active"):
        revisions.register("v3", "book.pdf", "v1")


def test_cache_coalesces_concurrent_work_and_returns_independent_copies():
    cache, compute = ResultCache(), MagicMock(return_value={"items": []})
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: cache.get_or_compute("same", compute), range(8)))
    compute.assert_called_once()
    results[0][0]["items"].append("changed")
    assert cache.get_or_compute("same", compute)[0] == {"items": []}


def test_answer_cache_is_invalidated_by_knowledge_and_document_scope():
    retriever = MagicMock()
    retriever.retrieve.return_value = SimpleNamespace(chunks=[RetrievalChunk(chunk_id="c", document_id="book", text="Supported fact.")], paths=[], subgraph=Subgraph())
    llm = MagicMock()
    llm.generate_json.return_value = {"answer": "Supported fact.", "claims": [{"text": "Supported fact.", "evidence_ids": ["S1"]}]}
    service = QueryService(Settings(), retriever, llm, cache=ResultCache())
    query = RetrievalQuery(question="Question", document_ids=["book"])
    assert not service.answer(query).cache_hit
    assert service.answer(query).cache_hit
    assert llm.generate_json.call_count == 1
    revisions.invalidate()
    assert not service.answer(query).cache_hit
    assert not service.answer(RetrievalQuery(question="Question", document_ids=["other"])).cache_hit


def test_unchanged_chunk_reuses_extraction_but_stamps_new_provenance(tmp_path):
    pipeline = MagicMock()
    pipeline.process_chunk.return_value = ExtractionResult(entities=[Entity(name="A", type="CONCEPT")], triplets=[Triplet(subject=Entity(name="A", type="CONCEPT"), predicate="LINKS", object=Entity(name="B", type="CONCEPT"))])
    first = DocumentChunk(id="old", doc_id="v1", text="Unchanged passage", chunk_index=0, char_start=0, char_end=17)
    second = first.model_copy(update={"id": "new", "doc_id": "v2"})
    assert not extract_cached(pipeline, first, Settings(), tmp_path)[1]
    result, reused = extract_cached(pipeline, second, Settings(), tmp_path)
    assert reused and result.triplets[0].source_doc_id == "v2" and result.triplets[0].source_chunk_id == "new"
    pipeline.process_chunk.assert_called_once()


def test_graph_paths_are_linked_to_original_passages():
    path = GraphPath(nodes=[Entity(name="A", type="CONCEPT"), Entity(name="B", type="CONCEPT")],
        relationships=[{"type": "LINKS", "source": "A", "target": "B", "source_chunk_id": "c", "source_doc_id": "book", "confidence": 0.8}], hops=1, score=1.5)
    result = SimpleNamespace(chunks=[RetrievalChunk(chunk_id="c", document_id="book", text="A links B.")], paths=[path])
    _, sources, paths = ContextBuilder.build(result)
    assert paths["P1"].source_ids == ["S1"]
    assert sources["S1"].chunk_id == "c"
    assert "not a probability" in paths["P1"].explanation


def test_stream_emits_progress_and_only_complete_validated_answer():
    from backend.main import create_app
    from backend.api.routes.query import get_query_service
    from backend.models.generation import AnswerResponse
    app = create_app()
    def answer(query, on_progress):
        on_progress("retrieval")
        on_progress("validation")
        return AnswerResponse(query=query.question, answer="this is irrelevant", subgraph=Subgraph())
    service = MagicMock()
    service.answer.side_effect = answer
    app.dependency_overrides[get_query_service] = lambda: service
    response = TestClient(app).post("/api/v1/query/answer/stream", json={"question": "Question"})
    assert response.status_code == 200
    assert '"stage": "retrieval"' in response.text
    assert response.text.index('"stage": "validation"') < response.text.index("event: answer")
    assert response.text.count("event: answer") == 1


def test_stream_propagates_errors_without_an_answer():
    from backend.main import create_app
    from backend.api.routes.query import get_query_service
    app, service = create_app(), MagicMock()
    service.answer.side_effect = ValueError("Missing valid citations")
    app.dependency_overrides[get_query_service] = lambda: service
    response = TestClient(app).post("/api/v1/query/answer/stream", json={"question": "Question"})
    assert "event: error" in response.text and "event: answer" not in response.text


def test_revisions_diff_rejects_unrelated_document():
    from backend.api.routes.documents import document_diff
    from fastapi import HTTPException
    revisions.register("v2", "book.pdf", "v1")
    with pytest.raises(HTTPException) as error:
        document_diff("v2", "unrelated", Settings())
    assert error.value.status_code == 400


@pytest.mark.parametrize("fail", [False, True])
def test_replacement_pipeline_preserves_old_data_until_success(tmp_path, fail):
    from backend.api.routes import documents as routes
    from backend.ingestion.chunker import TextChunker
    from backend.ingestion.parser import FileParser
    from backend.main import create_app
    old = {"document_id": "original", "filename": "old.txt", "status": "completed"}
    records = {"original": old}
    with patch.object(routes, "Neo4jClient"), patch.object(routes, "Neo4jRepository") as repo_cls, \
         patch.object(routes, "process_document_task") as background:
        repo = repo_cls.return_value
        repo.get_document_by_id.side_effect = lambda identifier: records.get(identifier)
        repo.upsert_document.side_effect = lambda metadata: records.update({metadata["document_id"]: metadata})
        response = TestClient(create_app()).post("/api/v1/documents/upload?replaces_document_id=original",
            files={"file": ("new.txt", b"A changed passage with new information.", "text/plain")})
        assert response.status_code == 200
        identifier = response.json()["document_id"]
        assert "original" not in revisions.excluded_ids() and identifier in revisions.excluded_ids()
        arguments = background.call_args.args
    with patch.object(routes, "Neo4jClient"), patch.object(routes, "Neo4jRepository") as repo_cls, \
         patch.object(routes, "ChromaClient"), patch.object(routes, "ChromaRepository") as vector_cls, \
         patch.object(routes, "ExtractionPipeline") as pipeline_cls:
        repo = repo_cls.return_value
        repo.get_document_by_id.side_effect = lambda doc_id: records.get(doc_id)
        repo.upsert_document.side_effect = lambda metadata: records.update({metadata["document_id"]: metadata})
        pipeline_cls.return_value.parser = FileParser()
        pipeline_cls.return_value.chunker = TextChunker(chunk_size=100, chunk_overlap=0)
        if fail:
            pipeline_cls.return_value.process_chunk.side_effect = RuntimeError("Extraction failed")
        else:
            pipeline_cls.return_value.process_chunk.return_value = ExtractionResult()
        routes.process_document_task(*arguments)
        repo.delete_document.assert_not_called()
        if fail:
            assert "original" not in revisions.excluded_ids() and identifier in revisions.excluded_ids()
            vector_cls.return_value.upsert_chunks.assert_not_called()
        else:
            assert "original" in revisions.excluded_ids() and identifier not in revisions.excluded_ids()
            vector_cls.return_value.upsert_chunks.assert_called_once()
        assert records["original"] == old


def test_restart_recovers_only_pending_uploads_without_deleting_original(tmp_path):
    from backend.api.routes import documents as routes
    routes.UPLOADS_DIR.mkdir(parents=True)
    original = routes.UPLOADS_DIR / "pending.txt"
    original.write_text("Accepted upload", encoding="utf-8")
    revisions.register("pending", "pending.txt")
    with patch.object(routes._recovery_pool, "submit") as submit:
        routes.resume_pending_ingestions(Settings())
        assert submit.call_args.args[3] == "pending"
        temporary = Path(submit.call_args.args[2])
        assert temporary.read_bytes() == original.read_bytes()
        temporary.unlink()
    assert original.exists()
