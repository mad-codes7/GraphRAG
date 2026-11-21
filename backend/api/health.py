"""
Dynamic GraphRAG — Health Check Endpoint

Reports service status and dependency availability.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends

from backend import __version__
from backend.config import Settings
from backend.dependencies import get_settings
from backend.storage.chroma_client import ChromaClient
from backend.storage.neo4j_client import Neo4jClient
from backend.utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(tags=["System"])


def _check_neo4j(settings: Settings) -> str:
    try:
        client = Neo4jClient(settings)
        with client.get_session() as session:
            session.run("RETURN 1").single()
        client.close()
        return "connected"
    except Exception as exc:
        logger.debug("Neo4j health check failed: %s", exc)
        return "disconnected"


def _check_chromadb(settings: Settings) -> str:
    try:
        client = ChromaClient(settings)
        client.get_chunks_collection().count()
        return "connected"
    except Exception as exc:
        logger.debug("ChromaDB health check failed: %s", exc)
        return "disconnected"


@router.get(
    "/health",
    summary="Service health check",
    description="Returns service status and live dependency availability.",
)
async def health_check(settings: Settings = Depends(get_settings)) -> dict:
    """Return current service health and live Neo4j, ChromaDB, and LLM status."""
    logger.debug("Health check requested")

    neo4j_status = _check_neo4j(settings)
    chroma_status = _check_chromadb(settings)
    llm_status = "configured" if settings.llm_api_key.strip() else "not_configured"

    return {
        "status": "healthy",
        "version": __version__,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "dependencies": {
            "neo4j": neo4j_status,
            "chromadb": chroma_status,
            "llm": llm_status,
        },
        "llm_info": {
            "provider": settings.llm_provider,
            "model": settings.llm_model,
        },
    }
