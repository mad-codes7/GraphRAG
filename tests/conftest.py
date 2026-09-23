"""
Dynamic GraphRAG — Shared Test Fixtures

Provides reusable pytest fixtures for the entire test suite.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app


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
