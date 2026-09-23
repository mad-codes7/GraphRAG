"""
Dynamic GraphRAG — Health Check Endpoint

Reports service status and dependency availability.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter

from backend import __version__
from backend.utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(tags=["System"])


@router.get(
    "/health",
    summary="Service health check",
    description="Returns service status and dependency availability.",
)
async def health_check() -> dict:
    """Return current service health.

    In later phases this will also probe Neo4j and ChromaDB connectivity.
    """
    logger.debug("Health check requested")

    return {
        "status": "healthy",
        "version": __version__,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "dependencies": {
            "neo4j": "not_configured",      # Phase 2
            "chromadb": "not_configured",    # Phase 2
            "llm": "not_configured",         # Phase 4
        },
    }
