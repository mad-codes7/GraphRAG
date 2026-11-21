"""
Tests for Document-Scoped Q&A, Document Deletion, and Live Ingestion Progress.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app
from backend.models.document import Document, DocumentChunk, DocumentMetadata
from backend.models.retrieval import RetrievalQuery
from backend.models.triplet import Entity, ExtractionResult, Triplet
from backend.retrieval.retriever import HybridRetriever
from backend.api.routes.documents import process_document_task


def test_document_metadata_has_processed_chunks_default() -> None:
    meta = DocumentMetadata(document_id="doc_123", filename="sample.pdf")
    assert meta.processed_chunks == 0
    assert meta.chunk_count == 0


def test_retrieval_query_accepts_document_ids() -> None:
    q_default = RetrievalQuery(question="Test?")
    assert q_default.document_ids is None

    q_scoped = RetrievalQuery(question="Test?", document_ids=["doc_1", "doc_2"])
    assert q_scoped.document_ids == ["doc_1", "doc_2"]


def test_hybrid_retriever_forwards_document_ids() -> None:
    settings = Settings()
    chroma_mock = MagicMock()
    chroma_mock.search_chunks.return_value = [
        {
            "id": "c1",
            "document": "Scoped text",
            "metadata": {"doc_id": "doc_1", "entities": '[{"name": "Alice", "type": "PERSON"}]'},
        }
    ]

    neo4j_mock = MagicMock()
    neo4j_mock.get_entity_by_name.return_value = {"name": "Alice", "type": "PERSON"}
    neo4j_mock.get_k_hop_neighborhood.return_value = []

    extractor_mock = MagicMock()
    extractor_mock.extract.return_value = []

    retriever = HybridRetriever(settings, chroma_mock, neo4j_mock, extractor_mock)
    query = RetrievalQuery(question="Who is Alice?", top_k=3, hops=2, document_ids=["doc_1"])
    result = retriever.retrieve(query)

    chroma_mock.search_chunks.assert_called_once_with("Who is Alice?", top_k=3, document_ids=["doc_1"])
    neo4j_mock.get_entity_by_name.assert_called_once_with("Alice", document_ids=["doc_1"])
    neo4j_mock.get_k_hop_neighborhood.assert_called_once_with("Alice", k=2, document_ids=["doc_1"])
    assert result.trace.vector_search["document_ids"] == ["doc_1"]
    assert result.trace.graph_traversal["document_ids"] == ["doc_1"]


def test_delete_document_endpoint_success_and_not_found() -> None:
    app = create_app()
    client = TestClient(app)

    with patch("backend.api.routes.documents.Neo4jClient"), \
         patch("backend.api.routes.documents.ChromaClient"), \
         patch("backend.api.routes.documents.Neo4jRepository") as mock_neo4j_cls, \
         patch("backend.api.routes.documents.ChromaRepository") as mock_chroma_cls:

        neo4j_instance = mock_neo4j_cls.return_value
        chroma_instance = mock_chroma_cls.return_value

        # Case 1: Document exists
        neo4j_instance.delete_document.return_value = True
        res = client.delete("/api/v1/documents/doc_abc")
        assert res.status_code == 200
        assert res.json() == {"status": "deleted", "document_id": "doc_abc"}
        neo4j_instance.delete_document.assert_called_once_with("doc_abc")
        chroma_instance.delete_chunks_by_doc_id.assert_called_once_with("doc_abc")

        # Case 2: Document not found
        neo4j_instance.delete_document.return_value = False
        res_404 = client.delete("/api/v1/documents/doc_missing")
        assert res_404.status_code == 404


def test_process_document_task_updates_processed_chunks(tmp_path) -> None:
    pdf_path = tmp_path / "dummy.pdf"
    pdf_path.write_bytes(b"%PDF-1.4 dummy")

    settings = Settings(embedding_provider="hashing")
    doc = Document(id="doc_1", filename="dummy.pdf", content="chunk one. chunk two.")
    chunks = [
        DocumentChunk(id="c1", doc_id="doc_1", text="chunk one.", chunk_index=0, char_start=0, char_end=10),
        DocumentChunk(id="c2", doc_id="doc_1", text="chunk two.", chunk_index=1, char_start=11, char_end=21),
    ]
    e1 = Entity(name="Alice", type="PERSON")
    e2 = Entity(name="Acme", type="ORG")
    triplet = Triplet(subject=e1, predicate="WORKS_AT", object=e2, source_doc_id="doc_1", source_chunk_id="c1")
    chunk_result = ExtractionResult(chunk_id="c1", entities=[e1, e2], triplets=[triplet])

    with patch("backend.api.routes.documents.Neo4jClient"), \
         patch("backend.api.routes.documents.ChromaClient"), \
         patch("backend.api.routes.documents.Neo4jRepository") as mock_neo4j_cls, \
         patch("backend.api.routes.documents.ChromaRepository"), \
         patch("backend.api.routes.documents.ExtractionPipeline") as mock_pipeline_cls:

        neo4j_instance = mock_neo4j_cls.return_value
        neo4j_instance.get_document_by_id.return_value = {"id": "doc_1", "status": "processing"}
        pipeline_instance = mock_pipeline_cls.return_value
        pipeline_instance.parser.parse.return_value = doc
        pipeline_instance.chunker.chunk_document.return_value = chunks
        pipeline_instance.process_chunk.return_value = chunk_result

        process_document_task(settings, str(pdf_path), "doc_1", "dummy.pdf")

        # Check all upsert_document calls recorded progressive processed_chunks
        upsert_calls = [call.args[0] for call in neo4j_instance.upsert_document.call_args_list]
        progress_values = [c["processed_chunks"] for c in upsert_calls]
        statuses = [c["status"] for c in upsert_calls]

        assert progress_values == [0, 1, 2, 2]
        assert statuses == ["processing", "processing", "processing", "completed"]


def test_process_document_task_stops_when_deleted_mid_processing(tmp_path) -> None:
    from backend.api.routes.documents import _cancelled_doc_ids

    pdf_path = tmp_path / "dummy2.pdf"
    pdf_path.write_bytes(b"%PDF-1.4 dummy")

    settings = Settings(embedding_provider="hashing")
    doc = Document(id="doc_cancel", filename="dummy2.pdf", content="chunk one. chunk two.")
    chunks = [
        DocumentChunk(id="c1", doc_id="doc_cancel", text="chunk one.", chunk_index=0, char_start=0, char_end=10),
        DocumentChunk(id="c2", doc_id="doc_cancel", text="chunk two.", chunk_index=1, char_start=11, char_end=21),
    ]

    _cancelled_doc_ids.add("doc_cancel")
    try:
        with patch("backend.api.routes.documents.Neo4jClient"), \
             patch("backend.api.routes.documents.ChromaClient"), \
             patch("backend.api.routes.documents.Neo4jRepository") as mock_neo4j_cls, \
             patch("backend.api.routes.documents.ChromaRepository"), \
             patch("backend.api.routes.documents.ExtractionPipeline") as mock_pipeline_cls:

            neo4j_instance = mock_neo4j_cls.return_value
            pipeline_instance = mock_pipeline_cls.return_value
            pipeline_instance.parser.parse.return_value = doc
            pipeline_instance.chunker.chunk_document.return_value = chunks

            process_document_task(settings, str(pdf_path), "doc_cancel", "dummy2.pdf")

            # Must not upsert document or process any chunks once cancelled
            neo4j_instance.upsert_document.assert_not_called()
            pipeline_instance.process_chunk.assert_not_called()
    finally:
        _cancelled_doc_ids.discard("doc_cancel")
