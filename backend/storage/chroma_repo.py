"""
Dynamic GraphRAG — ChromaDB Repository

Handles vector store operations for DocumentChunks and Entities.
"""

from __future__ import annotations

import json
from typing import Any

from backend.models.document import DocumentChunk
from backend.storage.chroma_client import ChromaClient
from backend.utils.logging import get_logger

logger = get_logger(__name__)


class ChromaRepository:
    """Repository for managing vector data in ChromaDB."""

    def __init__(self, client: ChromaClient) -> None:
        self.client = client
        self.chunks_collection = client.get_chunks_collection()
        self.entities_collection = client.get_entities_collection()

    def upsert_chunks(
        self, 
        chunks: list[DocumentChunk], 
        extracted_entities: list[dict[str, Any]] | None = None
    ) -> None:
        """Upsert a list of DocumentChunks into ChromaDB.
        
        Metadata includes doc_id, chunk_index, and optionally a JSON string
        of entities extracted from this chunk to bridge vector search back
        to the Knowledge Graph.
        """
        if not chunks:
            return

        ids = [chunk.id for chunk in chunks]
        documents = [chunk.text for chunk in chunks]
        
        metadatas = []
        for i, chunk in enumerate(chunks):
            meta: dict[str, Any] = {
                "doc_id": chunk.doc_id,
                "chunk_index": chunk.chunk_index,
            }
            if chunk.page_start is not None:
                meta["page_start"] = chunk.page_start
            if chunk.page_end is not None:
                meta["page_end"] = chunk.page_end
            # Merge original base metadata
            meta.update(chunk.metadata)
            
            # Add extracted entities if provided
            if extracted_entities and i < len(extracted_entities):
                # Chroma metadata values must be str, int, float, or bool
                meta["entities"] = json.dumps(extracted_entities[i])
                
            metadatas.append(meta)

        self.chunks_collection.upsert(
            ids=ids,
            documents=documents,
            metadatas=metadatas,
        )
        logger.info("Upserted %d chunks into ChromaDB", len(chunks))

    def search_chunks(self, query: str, top_k: int = 5) -> list[dict[str, Any]]:
        """Perform semantic search for relevant DocumentChunks."""
        if not query.strip():
            return []

        results = self.chunks_collection.query(
            query_texts=[query],
            n_results=top_k,
        )

        # Chroma returns lists of lists since it supports batched queries
        if not results["ids"] or not results["ids"][0]:
            return []

        search_results = []
        for i in range(len(results["ids"][0])):
            search_results.append({
                "id": results["ids"][0][i],
                "document": results["documents"][0][i] if results["documents"] else "",
                "metadata": results["metadatas"][0][i] if results["metadatas"] else {},
                "distance": results["distances"][0][i] if results.get("distances") else 0.0,
            })
            
        return search_results

    def clear_collections(self) -> None:
        """DANGER: Delete all data. (For tests)"""
        try:
            self.client.client.delete_collection(self.chunks_collection.name)
            self.client.client.delete_collection(self.entities_collection.name)
            # Re-create them empty
            self.chunks_collection = self.client.get_chunks_collection()
            self.entities_collection = self.client.get_entities_collection()
        except Exception:
            pass
