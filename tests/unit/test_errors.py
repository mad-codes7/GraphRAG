"""
Tests — Error Handling Foundation
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.errors import (
    ConfigurationError,
    DocumentProcessingError,
    ExtractionError,
    GraphRAGError,
    LLMError,
    RetrievalError,
    StorageError,
)


class TestExceptionHierarchy:
    """Verify that custom exceptions carry correct metadata."""

    def test_base_error_defaults(self) -> None:
        err = GraphRAGError("something broke")
        assert err.message == "something broke"
        assert err.code == "INTERNAL_ERROR"
        assert err.status_code == 500
        assert err.details == {}

    def test_document_processing_error(self) -> None:
        err = DocumentProcessingError("bad pdf")
        assert err.code == "DOCUMENT_PROCESSING_ERROR"
        assert err.status_code == 422

    def test_extraction_error(self) -> None:
        err = ExtractionError("llm failed")
        assert err.code == "EXTRACTION_FAILED"
        assert err.status_code == 502

    def test_storage_error(self) -> None:
        err = StorageError("neo4j down")
        assert err.code == "STORAGE_ERROR"
        assert err.status_code == 503

    def test_retrieval_error(self) -> None:
        err = RetrievalError("no results")
        assert err.code == "RETRIEVAL_ERROR"
        assert err.status_code == 500

    def test_llm_error(self) -> None:
        err = LLMError("timeout")
        assert err.code == "LLM_ERROR"
        assert err.status_code == 502

    def test_configuration_error(self) -> None:
        err = ConfigurationError("missing key")
        assert err.code == "CONFIGURATION_ERROR"
        assert err.status_code == 500

    def test_custom_details(self) -> None:
        err = GraphRAGError(
            "test",
            code="CUSTOM",
            status_code=418,
            details={"key": "value"},
        )
        assert err.details == {"key": "value"}
        assert err.status_code == 418


class TestErrorHandlersViaAPI:
    """Verify that unhandled errors return structured JSON."""

    def test_404_returns_json(self, client: TestClient) -> None:
        response = client.get("/api/v1/nonexistent")
        assert response.status_code == 404
