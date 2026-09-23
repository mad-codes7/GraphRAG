"""
Tests — Health Check Endpoint
"""

from __future__ import annotations

from fastapi.testclient import TestClient


class TestHealthEndpoint:
    """Verify the /api/v1/health endpoint."""

    def test_health_returns_200(self, client: TestClient) -> None:
        response = client.get("/api/v1/health")
        assert response.status_code == 200

    def test_health_status_is_healthy(self, client: TestClient) -> None:
        data = client.get("/api/v1/health").json()
        assert data["status"] == "healthy"

    def test_health_contains_version(self, client: TestClient) -> None:
        data = client.get("/api/v1/health").json()
        assert "version" in data
        assert isinstance(data["version"], str)

    def test_health_contains_timestamp(self, client: TestClient) -> None:
        data = client.get("/api/v1/health").json()
        assert "timestamp" in data

    def test_health_contains_dependencies(self, client: TestClient) -> None:
        data = client.get("/api/v1/health").json()
        deps = data["dependencies"]
        assert "neo4j" in deps
        assert "chromadb" in deps
        assert "llm" in deps
