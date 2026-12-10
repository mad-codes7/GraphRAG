"""Regression tests for the document graph endpoint."""

from unittest.mock import Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api.routes import documents


def test_missing_document_graph_returns_404(monkeypatch):
    repo = Mock()
    repo.get_document_by_id.return_value = None
    monkeypatch.setattr(documents, "Neo4jClient", Mock())
    monkeypatch.setattr(documents, "Neo4jRepository", Mock(return_value=repo))
    app = FastAPI()
    app.include_router(documents.router, prefix="/api/v1")

    response = TestClient(app).get("/api/v1/documents/missing-doc/graph")

    assert response.status_code == 404
    assert response.json() == {"detail": "Document not found"}
    repo.get_document_by_id.assert_called_once_with("missing-doc")
    repo.get_document_subgraph.assert_not_called()


def test_existing_document_graph_returns_subgraph(monkeypatch):
    repo = Mock()
    repo.get_document_by_id.return_value = {"document_id": "doc-1"}
    subgraph = {"nodes": [], "relationships": []}
    repo.get_document_subgraph.return_value = subgraph
    monkeypatch.setattr(documents, "Neo4jClient", Mock())
    monkeypatch.setattr(documents, "Neo4jRepository", Mock(return_value=repo))
    app = FastAPI()
    app.include_router(documents.router, prefix="/api/v1")

    response = TestClient(app).get("/api/v1/documents/doc-1/graph")

    assert response.status_code == 200
    assert response.json() == subgraph
    repo.get_document_subgraph.assert_called_once_with("doc-1")
