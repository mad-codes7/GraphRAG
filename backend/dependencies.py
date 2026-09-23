"""
Dynamic GraphRAG — FastAPI Dependency Injection

Provides shared dependencies (settings, clients) to route handlers
via FastAPI's ``Depends()`` mechanism.
"""

from __future__ import annotations

from functools import lru_cache

from backend.config import Settings


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the singleton Settings instance.

    Cached so the .env file is parsed only once per process lifetime.
    """
    return Settings()
