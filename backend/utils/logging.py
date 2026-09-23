"""
Dynamic GraphRAG — Structured Logging

Provides a pre-configured logger for the entire backend.
Uses Python's built-in logging with structured formatting.
"""

from __future__ import annotations

import logging
import sys
from typing import Literal


_LOG_FORMAT = (
    "%(asctime)s | %(levelname)-8s | %(name)-25s | %(message)s"
)
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

_configured = False


def setup_logging(
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO",
) -> None:
    """Configure the root logger for the backend.

    Safe to call multiple times — only the first call takes effect.
    """
    global _configured
    if _configured:
        return

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(fmt=_LOG_FORMAT, datefmt=_DATE_FORMAT))

    root = logging.getLogger("graphrag")
    root.setLevel(getattr(logging, level, logging.INFO))
    root.addHandler(handler)

    # Quieten noisy third-party loggers
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)

    _configured = True
    root.info("Logging initialised (level=%s)", level)


def get_logger(name: str) -> logging.Logger:
    """Return a child logger under the ``graphrag`` namespace.

    Example::

        logger = get_logger(__name__)
        logger.info("Processing document %s", doc_id)
    """
    return logging.getLogger(f"graphrag.{name}")
