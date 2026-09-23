"""
Dynamic GraphRAG — Embedding Utility

Provides ChromaDB-compatible embedding functions for Gemini, OpenAI,
and a deterministic fallback Hash-based embedder for tests.
"""

from __future__ import annotations

import hashlib
from typing import Any

from chromadb.api.types import Documents, EmbeddingFunction, Embeddings

from backend.config import Settings
from backend.utils.logging import get_logger

logger = get_logger(__name__)


def get_embedding_function(settings: Settings) -> EmbeddingFunction:
    """Return the configured EmbeddingFunction."""
    provider = settings.embedding_provider.lower()
    
    if provider == "hashing":
        logger.info("Using HashingEmbeddingFunction (offline deterministic fallback).")
        return HashingEmbeddingFunction(model_name=settings.embedding_model)
        
    if provider == "gemini":
        if not settings.embedding_api_key:
            raise ValueError("embedding_api_key required for gemini provider.")
        return GeminiEmbeddingFunction(
            api_key=settings.embedding_api_key,
            model_name=settings.embedding_model,
        )
        
    if provider == "openai":
        if not settings.embedding_api_key:
            raise ValueError("embedding_api_key required for openai provider.")
        return OpenAIEmbeddingFunction(
            api_key=settings.embedding_api_key,
            model_name=settings.embedding_model,
        )
        
    raise ValueError(f"Unsupported embedding provider: {provider}")


class HashingEmbeddingFunction(EmbeddingFunction):
    """Deterministic offline embedding using SHA-256 (for tests)."""
    
    def __init__(self, model_name: str = "hash", dim: int = 128) -> None:
        self.model_name = model_name
        self.dim = dim
        
    def __call__(self, input: Documents) -> Embeddings:
        embeddings: Embeddings = []
        for text in input:
            # Create a deterministic pseudorandom vector from text hash
            h = hashlib.sha256(text.encode("utf-8")).digest()
            # Map bytes to floats in [-1.0, 1.0]
            vector = [(float(b) / 127.5) - 1.0 for b in h[: self.dim]]
            # Pad if dim > 32
            while len(vector) < self.dim:
                vector.extend(vector[: self.dim - len(vector)])
            embeddings.append(vector)
        return embeddings


class GeminiEmbeddingFunction(EmbeddingFunction):
    """Embed using Google Gemini."""
    
    def __init__(self, api_key: str, model_name: str = "models/text-embedding-004") -> None:
        try:
            import google.generativeai as genai  # type: ignore[import-untyped]
        except ImportError as exc:
            raise ImportError("google-generativeai required for Gemini embeddings.") from exc
            
        genai.configure(api_key=api_key)
        
        # Format model name properly
        if not model_name.startswith("models/"):
            model_name = f"models/{model_name}"
            
        self.model_name = model_name
        
    def __call__(self, input: Documents) -> Embeddings:
        import google.generativeai as genai  # type: ignore[import-untyped]
        
        if not input:
            return []
            
        try:
            # Gemini accepts batches
            result = genai.embed_content(
                model=self.model_name,
                content=input,
                task_type="retrieval_document",
            )
            embeddings = result["embedding"]
            # Ensure it's a list of lists
            if isinstance(embeddings[0], float):
                return [embeddings]  # type: ignore
            return embeddings
        except Exception as exc:
            logger.error("Gemini embedding failed: %s", exc)
            raise


class OpenAIEmbeddingFunction(EmbeddingFunction):
    """Embed using OpenAI."""
    
    def __init__(self, api_key: str, model_name: str = "text-embedding-3-small") -> None:
        try:
            from openai import OpenAI  # type: ignore[import-untyped]
        except ImportError as exc:
            raise ImportError("openai required for OpenAI embeddings.") from exc
            
        self.client = OpenAI(api_key=api_key)
        self.model_name = model_name
        
    def __call__(self, input: Documents) -> Embeddings:
        if not input:
            return []
            
        try:
            # Create embedding batch
            response = self.client.embeddings.create(
                input=input,
                model=self.model_name,
            )
            return [data.embedding for data in response.data]
        except Exception as exc:
            logger.error("OpenAI embedding failed: %s", exc)
            raise
