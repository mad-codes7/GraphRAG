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
    """Manage vector storage and retrieval using ChromaDB."""

    def __init__(self, client: ChromaClient) -> None:
        self.client = client

        self.chunks_collection = client.get_chunks_collection()
        self.entities_collection = client.get_entities_collection()

        self._corpus = None
        self._corpus_lock = RLock()

    # Store document chunks

    def upsert_chunks(
        self,
        chunks: list[DocumentChunk],
        extracted_entities: list[dict[str, Any]] | None = None,
    ) -> None:

        if not chunks:
            return

        ids = []
        documents = []
        metadatas = []

        for index, chunk in enumerate(chunks):
            ids.append(chunk.id)
            documents.append(chunk.text)

            metadata = {
                "doc_id": chunk.doc_id,
                "chunk_index": chunk.chunk_index,
            }

            if chunk.page_start is not None:
                metadata["page_start"] = chunk.page_start

            if chunk.page_end is not None:
                metadata["page_end"] = chunk.page_end

            metadata.update(chunk.metadata)

            if extracted_entities and index < len(extracted_entities):
                metadata["entities"] = json.dumps(
                    extracted_entities[index]
                )

            metadatas.append(metadata)

        self.chunks_collection.upsert(
            ids=ids,
            documents=documents,
            metadatas=metadatas,
        )

        logger.info(
            "Upserted %d chunks into ChromaDB", len(chunks)
        )

        self._corpus = None

    # Semantic vector search

    def search_chunks(
        self,
        query: str,
        top_k: int = 5,
        document_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:

        if not query.strip() or document_ids == []:
            return []

        total_count = self.chunks_collection.count()

        if total_count == 0:
            return []

        query_params: dict[str, Any] = {
            "query_texts": [query],
            "n_results": min(top_k, total_count),
        }

        filters = []

        if document_ids:
            filters.append({
                "doc_id": {"$in": document_ids}
            })

        excluded_ids = revisions.excluded_ids()

        if excluded_ids:
            filters.append({
                "doc_id": {"$nin": excluded_ids}
            })

        if len(filters) == 1:
            query_params["where"] = filters[0]

        elif len(filters) > 1:
            query_params["where"] = {"$and": filters}

        response = self.chunks_collection.query(
            **query_params
        )

        if not response["ids"] or not response["ids"][0]:
            return []

        search_results = []

        for index, chunk_id in enumerate(response["ids"][0]):

            document = (
                response["documents"][0][index]
                if response["documents"]
                else ""
            )

            metadata = (
                response["metadatas"][0][index]
                if response["metadatas"]
                else {}
            )

            distance = (
                response["distances"][0][index]
                if response.get("distances")
                else 0.0
            )

            search_results.append({
                "id": chunk_id,
                "document": document,
                "metadata": metadata,
                "distance": distance,
            })

        return search_results

    # Keyword-based retrieval using BM25

    def keyword_search_chunks(
        self,
        query: str,
        top_k: int = 20,
        document_ids: list[str] | None = None,
    ):

        if document_ids == []:
            return []

        with self._corpus_lock:

            generation = revisions.generation()
            total_chunks = self.chunks_collection.count()

            stamp = (generation, total_chunks)

            refresh_required = (
                self._corpus is None
                or self._corpus[0] != stamp
                or self._corpus[1] < monotonic()
            )

            if refresh_required:

                corpus = []
                batch_size = 500

                for offset in range(
                    0, total_chunks, batch_size
                ):

                    response = self.chunks_collection.get(
                        limit=batch_size,
                        offset=offset,
                        include=["documents", "metadatas"],
                    )

                    for chunk_id, text, metadata in zip(
                        response["ids"],
                        response["documents"],
                        response["metadatas"],
                    ):

                        corpus.append({
                            "id": chunk_id,
                            "document": text or "",
                            "metadata": metadata or {},
                        })

                self._corpus = (
                    stamp,
                    monotonic() + 30,
                    corpus,
                )

            corpus = self._corpus[2]

        excluded_ids = set(revisions.excluded_ids())
        filtered_corpus = []

        for item in corpus:

            doc_id = item["metadata"].get("doc_id")

            if doc_id in excluded_ids:
                continue

            if document_ids is not None:
                if doc_id not in document_ids:
                    continue

            filtered_corpus.append(item)

        ranked_results = bm25(query, filtered_corpus)

        return ranked_results[:top_k]

    # Hybrid vector and keyword retrieval

    def hybrid_search_chunks(
        self,
        query,
        top_k=5,
        document_ids=None,
    ):

        candidate_count = min(100, top_k * 4)

        with ThreadPoolExecutor(max_workers=2) as executor:

            vector_task = executor.submit(
                self.search_chunks,
                query,
                candidate_count,
                document_ids,
            )

            keyword_task = executor.submit(
                self.keyword_search_chunks,
                query,
                candidate_count,
                document_ids,
            )

            try:
                vector_results = vector_task.result()

            except Exception:
                logger.warning(
                    "Vector search unavailable; using keyword retrieval",
                    exc_info=True,
                )

                vector_results = []

            keyword_results = keyword_task.result()

            return fuse(
                vector_results,
                keyword_results,
                top_k,
            )

    # Delete chunks belonging to a document

    def delete_chunks_by_doc_id(
        self,
        doc_id: str,
    ) -> None:

        if not doc_id:
            return

        try:
            self.chunks_collection.delete(
                where={"doc_id": doc_id}
            )

            self._corpus = None

            logger.info(
                "Deleted ChromaDB chunks for document %s",
                doc_id,
            )

        except Exception as exc:
            logger.warning(
                "Failed to delete ChromaDB chunks for %s: %s",
                doc_id,
                exc,
            )

    # Reset database collections for testing

    def clear_collections(self) -> None:

        try:
            self.client.client.delete_collection(
                self.chunks_collection.name
            )

            self.client.client.delete_collection(
                self.entities_collection.name
            )

            self.chunks_collection = (
                self.client.get_chunks_collection()
            )

            self.entities_collection = (
                self.client.get_entities_collection()
            )

        except Exception:
            pass