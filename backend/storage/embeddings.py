"""
Dynamic GraphRAG — Embedding Provider Abstraction

A provider-agnostic interface for turning text into dense vectors,
plus concrete implementations:

* :class:`GeminiEmbeddingProvider` — Google ``text-embedding-004`` etc.
* :class:`OpenAIEmbeddingProvider` — OpenAI ``text-embedding-3-*``.
* :class:`HashingEmbeddingProvider` — a deterministic, dependency-free
  fallback used for offline tests and when no API key is configured.
  It is **not** semantically meaningful, but it is stable and lets the
  storage / search mechanics run without network access.

:func:`create_embedding_provider` selects a provider from
:class:`~backend.config.Settings`, falling back to hashing when a real
provider is requested but no API key is present.
"""

from __future__ import annotations

import hashlib
import math
from abc import ABC, abstractmethod

from backend.config import Settings
from backend.errors import StorageError
from backend.utils.logging import get_logger

logger = get_logger(__name__)

Vector = list[float]


class EmbeddingProvider(ABC):
    """Abstract base for text embedding providers."""

    #: Human-readable provider name (used to tag Chroma collections).
    name: str = "base"
    #: Fixed output dimensionality of the produced vectors.
    dimension: int = 0

    @abstractmethod
    def embed_texts(self, texts: list[str]) -> list[Vector]:
        """Embed a batch of documents. Returns one vector per input."""

    def embed_query(self, text: str) -> Vector:
        """Embed a single query string.

        Defaults to :meth:`embed_texts`; providers may override when the
        model distinguishes document vs. query embeddings.
        """
        return self.embed_texts([text])[0]


# ── Deterministic offline provider ───────────────────────────


class HashingEmbeddingProvider(EmbeddingProvider):
    """A deterministic hashing embedding — no external dependencies.

    Uses the hashing-trick: each token is hashed into a bucket and its
    contribution accumulated, then the vector is L2-normalised. Identical
    text always yields the identical vector, and texts sharing tokens end
    up closer than texts that share none — enough to exercise similarity
    search offline, though not a substitute for a real semantic model.
    """

    name = "hashing"

    def __init__(self, dimension: int = 256) -> None:
        if dimension < 8:
            raise ValueError("dimension must be >= 8")
        self.dimension = dimension

    def embed_texts(self, texts: list[str]) -> list[Vector]:
        return [self._embed_one(t) for t in texts]

    def _embed_one(self, text: str) -> Vector:
        vec = [0.0] * self.dimension
        tokens = text.lower().split()
        for token in tokens:
            digest = hashlib.md5(token.encode("utf-8")).digest()
            bucket = int.from_bytes(digest[:4], "big") % self.dimension
            sign = 1.0 if digest[4] & 1 else -1.0
            vec[bucket] += sign
        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0:
            vec = [v / norm for v in vec]
        return vec


# ── Real providers ───────────────────────────────────────────


class GeminiEmbeddingProvider(EmbeddingProvider):
    """Google Gemini embeddings via ``google-generativeai``."""

    name = "gemini"

    def __init__(self, api_key: str, model: str = "text-embedding-004") -> None:
        if not api_key:
            raise StorageError("Gemini embedding provider requires an API key")
        self.api_key = api_key
        self.model = model if model.startswith("models/") else f"models/{model}"
        # text-embedding-004 emits 768-dim vectors.
        self.dimension = 768

    def embed_texts(self, texts: list[str]) -> list[Vector]:
        return [self._embed(t, "retrieval_document") for t in texts]

    def embed_query(self, text: str) -> Vector:
        return self._embed(text, "retrieval_query")

    def _embed(self, text: str, task_type: str) -> Vector:
        try:
            import google.generativeai as genai  # type: ignore[import-untyped]
        except ImportError as exc:  # pragma: no cover - env guard
            raise StorageError(
                "google-generativeai is required for Gemini embeddings"
            ) from exc
        genai.configure(api_key=self.api_key)
        resp = genai.embed_content(model=self.model, content=text, task_type=task_type)
        vec = resp["embedding"]
        self.dimension = len(vec)
        return list(vec)


class OpenAIEmbeddingProvider(EmbeddingProvider):
    """OpenAI embeddings via the ``openai`` SDK."""

    name = "openai"

    def __init__(self, api_key: str, model: str = "text-embedding-3-small") -> None:
        if not api_key:
            raise StorageError("OpenAI embedding provider requires an API key")
        self.api_key = api_key
        self.model = model
        self.dimension = 1536

    def embed_texts(self, texts: list[str]) -> list[Vector]:
        try:
            from openai import OpenAI  # type: ignore[import-untyped]
        except ImportError as exc:  # pragma: no cover - env guard
            raise StorageError("openai is required for OpenAI embeddings") from exc
        client = OpenAI(api_key=self.api_key)
        resp = client.embeddings.create(model=self.model, input=texts)
        self.dimension = len(resp.data[0].embedding)
        return [list(d.embedding) for d in resp.data]


# ── Factory ───────────────────────────────────────────────────


def create_embedding_provider(settings: Settings) -> EmbeddingProvider:
    """Build an :class:`EmbeddingProvider` from application settings.

    Falls back to :class:`HashingEmbeddingProvider` when a real provider
    is configured but no API key is available, so the system remains
    usable (and testable) offline.
    """
    provider = settings.embedding_provider.lower()

    if provider == "hashing":
        logger.info("Using HashingEmbeddingProvider (offline, non-semantic)")
        return HashingEmbeddingProvider()

    key = settings.embedding_api_key or settings.llm_api_key
    if not key:
        logger.warning(
            "No embedding API key set for provider '%s'; "
            "falling back to HashingEmbeddingProvider",
            provider,
        )
        return HashingEmbeddingProvider()

    if provider == "gemini":
        return GeminiEmbeddingProvider(api_key=key, model=settings.embedding_model)
    if provider == "openai":
        return OpenAIEmbeddingProvider(api_key=key, model=settings.embedding_model)

    raise StorageError(f"Unknown embedding provider: {settings.embedding_provider}")
