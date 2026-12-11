"""
Tests — Configuration Module
"""

from __future__ import annotations

from backend.config import Settings


class TestSettings:
    """Verify Settings loads and validates correctly."""

    def test_default_settings_are_valid(self) -> None:
        """Settings with all defaults should not raise."""
        settings = Settings(
            _env_file=None,
            llm_api_key="test",
            embedding_api_key="test",
            neo4j_password="test",
        )
        assert settings.llm_provider == "gemini"
        assert settings.app_port == 8000

    def test_cors_origins_from_json_string(self) -> None:
        settings = Settings(
            cors_origins='["http://a.com", "http://b.com"]',
            llm_api_key="test",
            embedding_api_key="test",
            neo4j_password="test",
        )
        assert settings.cors_origins == ["http://a.com", "http://b.com"]

    def test_cors_origins_from_list(self) -> None:
        settings = Settings(
            cors_origins=["http://x.com"],
            llm_api_key="test",
            embedding_api_key="test",
            neo4j_password="test",
        )
        assert settings.cors_origins == ["http://x.com"]

    def test_max_file_size_bytes(self) -> None:
        settings = Settings(
            max_file_size_mb=10,
            llm_api_key="test",
            embedding_api_key="test",
            neo4j_password="test",
        )
        assert settings.max_file_size_bytes == 10 * 1024 * 1024

    def test_chroma_persist_path_is_resolved(self) -> None:
        settings = Settings(
            chroma_persist_dir="./test_data",
            llm_api_key="test",
            embedding_api_key="test",
            neo4j_password="test",
        )
        assert settings.chroma_persist_path.is_absolute()
