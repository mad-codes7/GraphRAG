"""
Dynamic GraphRAG — FastAPI Application Entry Point

Creates and configures the FastAPI app with:
- CORS middleware
- Exception handlers
- API routes
- Logging
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend import __version__
from backend.api import health
from backend.config import Settings
from backend.api.health import router as health_router
from backend.api.routes.retrieval import router as retrieval_router
from backend.api.routes.query import router as query_router
from backend.api.routes.documents import router as documents_router
from backend.dependencies import get_settings
from backend.errors import register_error_handlers
from backend.utils.logging import get_logger, setup_logging


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Application startup / shutdown lifecycle."""
    settings: Settings = get_settings()
    setup_logging(level=settings.log_level)
    logger = get_logger(__name__)
    logger.info(
        "Dynamic GraphRAG v%s starting on %s:%s",
        __version__,
        settings.app_host,
        settings.app_port,
    )
    from backend.api.routes.documents import resume_pending_ingestions
    resume_pending_ingestions(settings)
    yield
    from backend.runtime import close_shared_clients
    close_shared_clients()
    logger.info("Dynamic GraphRAG shutting down")


def create_app() -> FastAPI:
    """Factory function that builds and returns the FastAPI application."""
    settings = get_settings()

    app = FastAPI(
        title="Dynamic GraphRAG API",
        description=(
            "Real-Time Knowledge Graph Integration for Accurate "
            "and Explainable Text Generation"
        ),
        version=__version__,
        lifespan=lifespan,
    )

    # ── Middleware ────────────────────────────────────────────
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── Error Handlers ───────────────────────────────────────
    register_error_handlers(app)

    # ── Routes ───────────────────────────────────────────────
    app.include_router(health_router, prefix="/api/v1")
    app.include_router(retrieval_router, prefix="/api/v1")
    app.include_router(query_router, prefix="/api/v1")
    app.include_router(documents_router, prefix="/api/v1")
    return app


# The application instance used by `uvicorn backend.main:app`
app = create_app()
