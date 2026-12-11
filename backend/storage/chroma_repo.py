"""
Dynamic GraphRAG — ChromaDB Repository

Handles vector store operations for DocumentChunks and Entities.
"""

from __future__ import annotations

import json
from threading import RLock
from time import monotonic
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from backend.models.document import DocumentChunk
from backend.storage.chroma_client import ChromaClient
from backend.utils.logging import get_logger
from backend.storage.revisions import revisions
from backend.retrieval.ranking import bm25, fuse

logger = get_logger(__name__)


class ChromaRepository:
    """Repository for managing vector data in ChromaDB."""

    def __init__(self, client: ChromaClient) -> None:
        self.client = client
        self.chunks_collection = client.get_chunks_collection()
        self.entities_collection = client.get_entities_collection()
        self._corpus = None
        self._corpus_lock = RLock()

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
        self._corpus = None

    def search_chunks(
        self,
        query: str,
        top_k: int = 5,
        document_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Perform semantic search for relevant DocumentChunks, optionally scoped to document_ids."""
        if not query.strip():
            return []

        if document_ids is not None and len(document_ids) == 0:
            return []

        total_count = self.chunks_collection.count()
        if total_count == 0:
            return []

        query_kwargs: dict[str, Any] = {
            "query_texts": [query],
            "n_results": min(top_k, total_count),
        }
        filters = []
        if document_ids:
            filters.append({"doc_id": {"$in": document_ids}})
        excluded = revisions.excluded_ids()
        if excluded:
            filters.append({"doc_id": {"$nin": excluded}})
        if filters:
            query_kwargs["where"] = filters[0] if len(filters) == 1 else {"$and": filters}

        results = self.chunks_collection.query(**query_kwargs)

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

    def keyword_search_chunks(self, query: str, top_k=20, document_ids=None):
        if document_ids == []:
            return []
        with self._corpus_lock:
            stamp = (revisions.generation(), self.chunks_collection.count())
            if self._corpus is None or self._corpus[0] != stamp or self._corpus[1] < monotonic():
                corpus = []
                for offset in range(0, stamp[1], 500):
                    result = self.chunks_collection.get(limit=500, offset=offset, include=["documents", "metadatas"])
                    corpus.extend({"id": identifier, "document": text or "", "metadata": metadata or {}}
                                  for identifier, text, metadata in zip(result["ids"], result["documents"], result["metadatas"]))
                self._corpus = (stamp, monotonic() + 30, corpus)
            corpus = self._corpus[2]
        excluded = set(revisions.excluded_ids())
        corpus = [item for item in corpus if item["metadata"].get("doc_id") not in excluded
                  and (document_ids is None or item["metadata"].get("doc_id") in document_ids)]
        return bm25(query, corpus)[:top_k]

    def hybrid_search_chunks(self, query, top_k=5, document_ids=None):
        size = min(100, top_k * 4)
        with ThreadPoolExecutor(max_workers=2) as pool:
            vector = pool.submit(self.search_chunks, query, size, document_ids)
            keyword = pool.submit(self.keyword_search_chunks, query, size, document_ids)
            try:
                vector_results = vector.result()
            except Exception:
                logger.warning("Vector search unavailable; using keyword retrieval", exc_info=True)
                vector_results = []
            return fuse(vector_results, keyword.result(), top_k)

    def delete_chunks_by_doc_id(self, doc_id: str) -> None:
        """Delete all vector chunks belonging to a specific document."""
        if not doc_id:
            return
        try:
            self.chunks_collection.delete(where={"doc_id": doc_id})
            self._corpus = None
            logger.info("Deleted ChromaDB chunks for document %s", doc_id)
        except Exception as exc:
            logger.warning("Failed to delete ChromaDB chunks for %s: %s", doc_id, exc)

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
