"""
Dynamic GraphRAG — FastAPI Application Entry Point

Initializes the API server with CORS middleware, structured error handlers,
lifecycle hooks, and versioned route modules.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend import __version__
from backend.api import health  # noqa: F401
from backend.api.health import router as health_router
from backend.api.routes.documents import router as documents_router
from backend.api.routes.query import router as query_router
from backend.api.routes.retrieval import router as retrieval_router
from backend.config import Settings
from backend.dependencies import get_settings
from backend.errors import register_error_handlers
from backend.utils.logging import get_logger, setup_logging


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Manage startup recovery and graceful client teardown."""
    cfg: Settings = get_settings()
    setup_logging(level=cfg.log_level)
    app_logger = get_logger(__name__)
    app_logger.info(
        "Dynamic GraphRAG v%s starting on %s:%s",
        __version__,
        cfg.app_host,
        cfg.app_port,
    )

    from backend.api.routes.documents import resume_pending_ingestions

    resume_pending_ingestions(cfg)
    yield

    from backend.runtime import close_shared_clients

    close_shared_clients()
    app_logger.info("Dynamic GraphRAG shutting down")


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application instance."""
    cfg = get_settings()

    fastapi_app = FastAPI(
        title="Dynamic GraphRAG API",
        description=(
            "Real-Time Knowledge Graph Integration for Accurate "
            "and Explainable Text Generation"
        ),
        version=__version__,
        lifespan=lifespan,
    )

    fastapi_app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_error_handlers(fastapi_app)

    for api_router in (health_router, retrieval_router, query_router, documents_router):
        fastapi_app.include_router(api_router, prefix="/api/v1")

    return fastapi_app


# Entry point exposed for ASGI servers (e.g. `uvicorn backend.main:app`)
app = create_app()
