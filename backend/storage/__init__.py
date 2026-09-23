"""Dynamic GraphRAG — Storage Layer Package.

Provides clients for Neo4j (knowledge graph) and ChromaDB (vector store),
plus a hybrid ingestor that writes to both while preserving the shared
identifiers (``document_id`` / ``chunk_id`` / entity ids) that join them.
"""

from backend.storage.embeddings import (
    EmbeddingProvider,
    GeminiEmbeddingProvider,
    HashingEmbeddingProvider,
    OpenAIEmbeddingProvider,
    create_embedding_provider,
)
from backend.storage.graph_repository import GraphRepository
from backend.storage.ingestor import HybridIngestor
from backend.storage.neo4j_client import Neo4jClient
from backend.storage.vector_store import ChromaVectorStore

__all__ = [
    "Neo4jClient",
    "GraphRepository",
    "ChromaVectorStore",
    "HybridIngestor",
    "EmbeddingProvider",
    "HashingEmbeddingProvider",
    "GeminiEmbeddingProvider",
    "OpenAIEmbeddingProvider",
    "create_embedding_provider",
]
