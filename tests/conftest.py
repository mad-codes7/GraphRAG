"""
Dynamic GraphRAG — Shared Test Fixtures

Provides reusable pytest fixtures for the entire test suite.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app


@pytest.fixture(autouse=True)
def isolate_revision_state(tmp_path, monkeypatch):
    # Tests must never write revision/cache state into the user's knowledge base.
    from backend.storage.revisions import revisions
    from backend.api.routes import documents
    monkeypatch.setattr(revisions, "path", tmp_path / "revisions.sqlite3")
    monkeypatch.setattr(documents, "UPLOADS_DIR", tmp_path / "uploads")


@pytest.fixture(autouse=True)
def isolate_unit_health_checks(request, monkeypatch):
    if "unit" in request.path.parts:
        from backend.api import health
        monkeypatch.setattr(health, "_check_neo4j", lambda settings: "connected")
        monkeypatch.setattr(health, "_check_chromadb", lambda settings: "connected")


@pytest.fixture(scope="session")
def test_settings() -> Settings:
    """Return a Settings instance for testing.

    Uses defaults (no .env file needed for unit tests).
    """
    return Settings(
        llm_api_key="test-key-not-real",
        embedding_api_key="test-key-not-real",
        neo4j_password="test",
        log_level="DEBUG",
    )


@pytest.fixture(scope="session")
def app():
    """Create a fresh FastAPI app for testing."""
    return create_app()


@pytest.fixture(scope="session")
def client(app) -> TestClient:
    """Provide a synchronous test client bound to the app."""
    return TestClient(app)
