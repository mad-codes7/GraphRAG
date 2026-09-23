"""
Dynamic GraphRAG — Error Handling Foundation

Defines application-specific exception hierarchy and FastAPI exception
handlers that return structured JSON error responses.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from backend.utils.logging import get_logger

logger = get_logger(__name__)


# ── Exception Hierarchy ─────────────────────────────────────────────


class GraphRAGError(Exception):
    """Base exception for all Dynamic GraphRAG errors."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "INTERNAL_ERROR",
        status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.details = details or {}


class DocumentProcessingError(GraphRAGError):
    """Raised when document parsing or chunking fails."""

    def __init__(self, message: str, **kwargs: Any) -> None:
        super().__init__(message, code="DOCUMENT_PROCESSING_ERROR", status_code=422, **kwargs)


class ExtractionError(GraphRAGError):
    """Raised when entity/relation extraction fails."""

    def __init__(self, message: str, **kwargs: Any) -> None:
        super().__init__(message, code="EXTRACTION_FAILED", status_code=502, **kwargs)


class StorageError(GraphRAGError):
    """Raised when Neo4j or ChromaDB operations fail."""

    def __init__(self, message: str, **kwargs: Any) -> None:
        super().__init__(message, code="STORAGE_ERROR", status_code=503, **kwargs)


class RetrievalError(GraphRAGError):
    """Raised when the retrieval pipeline fails."""

    def __init__(self, message: str, **kwargs: Any) -> None:
        super().__init__(message, code="RETRIEVAL_ERROR", status_code=500, **kwargs)


class LLMError(GraphRAGError):
    """Raised when the LLM service call fails."""

    def __init__(self, message: str, **kwargs: Any) -> None:
        super().__init__(message, code="LLM_ERROR", status_code=502, **kwargs)


class ConfigurationError(GraphRAGError):
    """Raised when required configuration is missing or invalid."""

    def __init__(self, message: str, **kwargs: Any) -> None:
        super().__init__(message, code="CONFIGURATION_ERROR", status_code=500, **kwargs)


# ── FastAPI Exception Handlers ──────────────────────────────────────


def _error_response(
    code: str,
    message: str,
    status_code: int,
    details: dict[str, Any] | None = None,
) -> JSONResponse:
    """Build a uniform JSON error response."""
    body: dict[str, Any] = {
        "error": {
            "code": code,
            "message": message,
        }
    }
    if details:
        body["error"]["details"] = details
    return JSONResponse(status_code=status_code, content=body)


async def graphrag_error_handler(request: Request, exc: GraphRAGError) -> JSONResponse:
    """Handle all GraphRAGError subclasses."""
    logger.error(
        "GraphRAGError [%s]: %s | details=%s",
        exc.code,
        exc.message,
        exc.details,
    )
    return _error_response(exc.code, exc.message, exc.status_code, exc.details)


async def generic_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Catch-all for unexpected exceptions."""
    logger.exception("Unhandled exception: %s", exc)
    return _error_response(
        code="INTERNAL_ERROR",
        message=f"An unexpected error occurred: {str(exc)}",
        status_code=500,
    )


def register_error_handlers(app: FastAPI) -> None:
    """Attach all exception handlers to the FastAPI application."""
    app.add_exception_handler(GraphRAGError, graphrag_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, generic_error_handler)
