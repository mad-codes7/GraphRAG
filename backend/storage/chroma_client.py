"""
Dynamic GraphRAG — ChromaDB Connection Manager
"""

from __future__ import annotations

import chromadb
from chromadb.api import ClientAPI

from backend.config import Settings
from backend.utils.embedding import get_embedding_function
from backend.utils.logging import get_logger

logger = get_logger(__name__)


class ChromaClient:
    """Manages connection to the ChromaDB local vector store."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.persist_dir = str(settings.chroma_persist_path)
        self.embedding_function = get_embedding_function(settings)
        
        self._client: ClientAPI | None = None

    @property
    def client(self) -> ClientAPI:
        """Get or initialize the ChromaDB client."""
        if self._client is None:
            logger.info("Initializing ChromaDB PersistentClient at %s", self.persist_dir)
            self._client = chromadb.PersistentClient(path=self.persist_dir)
        return self._client

    def get_chunks_collection(self) -> chromadb.Collection:
        """Get or create the document chunks collection."""
        return self.client.get_or_create_collection(
            name=self.settings.chroma_collection_chunks,
            embedding_function=self.embedding_function,
        )

    def get_entities_collection(self) -> chromadb.Collection:
        """Get or create the entity descriptions collection."""
        return self.client.get_or_create_collection(
            name=self.settings.chroma_collection_entities,
            embedding_function=self.embedding_function,
        )
