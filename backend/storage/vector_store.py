"""
Dynamic GraphRAG — ChromaDB Vector Store

Wraps a persistent ChromaDB collection for document chunks. Each stored
record carries the identifiers needed to join back to the Neo4j graph:

* ``chunk_id``      — the :class:`~backend.models.document.DocumentChunk` id
* ``document_id``   — the parent :class:`~backend.models.document.Document` id
* ``source``        — human-readable origin (filename)
* ``entity_ids``    — comma-joined ids of entities referenced in the chunk
* ``entity_names``  — comma-joined canonical names of those entities

Embeddings are produced by an injected
:class:`~backend.storage.embeddings.EmbeddingProvider`, wrapped in a
Chroma ``EmbeddingFunction`` adapter so the same model is used for both
insertion and query. This avoids Chroma's default model download and
keeps the store usable offline.
"""





from __future__ import annotations

from typing import Any

from backend.config import Settings
from backend.errors import StorageError
from backend.models.document import DocumentChunk
from backend.storage.embeddings import (
    EmbeddingProvider,
    create_embedding_provider,
)
from backend.utils.logging import get_logger


logger = get_logger(__name__)


class _ChromaEmbeddingAdapter:
    """Connect the project's embedding provider with ChromaDB."""

    def __init__(self, provider: EmbeddingProvider) -> None:
        self._provider = provider

    def __call__(self, input: list[str]) -> list[list[float]]:
        texts = list(input)
        return self._provider.embed_texts(texts)

    @staticmethod
    def name() -> str:
        return "graphrag_embedding_provider"

    def get_config(self) -> dict[str, Any]:
        return {
            "provider": self._provider.name,
            "dimension": self._provider.dimension,
        }

    @classmethod
    def build_from_config(
        cls, config: dict[str, Any]
    ) -> "_ChromaEmbeddingAdapter":

        from backend.storage.embeddings import HashingEmbeddingProvider

        provider = HashingEmbeddingProvider()
        return cls(provider)


class ChromaVectorStore:
    """Manage document chunk storage and retrieval using ChromaDB."""

    def __init__(
        self,
        settings: Settings,
        embedding_provider: EmbeddingProvider | None = None,
        *,
        in_memory: bool = False,
    ) -> None:

        self.settings = settings

        self.provider = (
            embedding_provider or create_embedding_provider(settings)
        )

        self._ef = _ChromaEmbeddingAdapter(self.provider)
        self._in_memory = in_memory

        self._client: Any | None = None
        self._collection: Any | None = None

    # Client management

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = self._create_client()

        return self._client

    def _create_client(self) -> Any:
        try:
            import chromadb

        except ImportError as exc:
            raise StorageError(
                "The 'chromadb' package is required. "
                "Install with: pip install chromadb"
            ) from exc

        if self._in_memory:
            logger.info("Creating in-memory ChromaDB client")
            return chromadb.EphemeralClient()

        path = str(self.settings.chroma_persist_path)

        logger.info(
            "Creating persistent ChromaDB client at %s", path
        )

        return chromadb.PersistentClient(path=path)

    # Collection management

    @property
    def collection(self) -> Any:
        if self._collection is None:
            self._collection = self.init_collection()

        return self._collection

    def init_collection(self) -> Any:
        """Initialize or retrieve the existing chunk collection."""

        collection_name = self.settings.chroma_collection_chunks

        try:
            collection = self.client.get_or_create_collection(
                name=collection_name,
                embedding_function=self._ef,
                metadata={"hnsw:space": "cosine"},
            )

        except Exception as exc:
            raise StorageError(
                f"Failed to init Chroma collection: {exc}"
            ) from exc

        logger.debug(
            "Chroma collection '%s' ready (%d docs)",
            collection_name,
            collection.count(),
        )

        return collection

    # Document storage

    def add_chunk(
        self,
        chunk: DocumentChunk,
        *,
        source: str = "",
        entity_ids: list[str] | None = None,
        entity_names: list[str] | None = None,
    ) -> None:
        """Store or update an individual document chunk."""

        self.add_chunks(
            chunks=[chunk],
            sources={chunk.id: source} if source else None,
            entity_ids={chunk.id: entity_ids or []},
            entity_names={chunk.id: entity_names or []},
        )

    def add_chunks(
        self,
        chunks: list[DocumentChunk],
        *,
        sources: dict[str, str] | None = None,
        entity_ids: dict[str, list[str]] | None = None,
        entity_names: dict[str, list[str]] | None = None,
    ) -> int:
        """Store multiple chunks without duplicating existing IDs."""

        if not chunks:
            return 0

        sources = sources or {}
        entity_ids = entity_ids or {}
        entity_names = entity_names or {}

        ids = []
        documents = []
        metadatas = []

        for chunk in chunks:
            chunk_id = chunk.id

            source = sources.get(
                chunk_id,
                chunk.metadata.get("source", ""),
            )

            metadata = {
                "chunk_id": chunk_id,
                "document_id": chunk.doc_id,
                "chunk_index": chunk.chunk_index,
                "source": source,
                "entity_ids": ",".join(
                    entity_ids.get(chunk_id, [])
                ),
                "entity_names": ",".join(
                    entity_names.get(chunk_id, [])
                ),
            }

            ids.append(chunk_id)
            documents.append(chunk.text)
            metadatas.append(metadata)

        try:
            self.collection.upsert(
                ids=ids,
                documents=documents,
                metadatas=metadatas,
            )

        except Exception as exc:
            raise StorageError(
                f"Chroma upsert failed: {exc}"
            ) from exc

        logger.info(
            "Upserted %d chunk(s) into vector store", len(ids)
        )

        return len(ids)

    # Similarity-based retrieval

    def similarity_search(
        self,
        query: str,
        top_k: int = 5,
        where: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Find document chunks similar to the input query."""

        try:
            query_vector = self.provider.embed_query(query)

            response = self.collection.query(
                query_embeddings=[query_vector],
                n_results=top_k,
                where=where or None,
                include=[
                    "documents",
                    "metadatas",
                    "distances",
                ],
            )

        except Exception as exc:
            raise StorageError(
                f"Chroma query failed: {exc}"
            ) from exc

        ids = (response.get("ids") or [[]])[0]
        documents = (response.get("documents") or [[]])[0]
        metadatas = (response.get("metadatas") or [[]])[0]
        distances = (response.get("distances") or [[]])[0]

        results = []

        for index, chunk_id in enumerate(ids):

            metadata = (
                metadatas[index]
                if index < len(metadatas)
                else {}
            )

            text = (
                documents[index]
                if index < len(documents)
                else ""
            )

            distance = (
                distances[index]
                if index < len(distances)
                else None
            )

            score = (
                1.0 - distance
                if distance is not None
                else None
            )

            result = {
                "chunk_id": metadata.get("chunk_id", chunk_id),
                "document_id": metadata.get("document_id", ""),
                "text": text,
                "source": metadata.get("source", ""),
                "entity_ids": _split_csv(
                    metadata.get("entity_ids", "")
                ),
                "entity_names": _split_csv(
                    metadata.get("entity_names", "")
                ),
                "score": score,
                "distance": distance,
            }

            results.append(result)

        return results

    # Direct chunk retrieval

    def get_by_chunk_id(
        self, chunk_id: str
    ) -> dict[str, Any] | None:
        """Retrieve a stored chunk using its unique identifier."""

        response = self.collection.get(
            ids=[chunk_id],
            include=["documents", "metadatas"],
        )

        ids = response.get("ids") or []

        if not ids:
            return None

        metadata = (response.get("metadatas") or [{}])[0]
        document = (response.get("documents") or [""])[0]

        return {
            "chunk_id": ids[0],
            "document_id": metadata.get("document_id", ""),
            "text": document,
            "source": metadata.get("source", ""),
            "entity_ids": _split_csv(
                metadata.get("entity_ids", "")
            ),
            "entity_names": _split_csv(
                metadata.get("entity_names", "")
            ),
        }

    # Utility operations

    def count(self) -> int:
        """Return the total number of stored chunks."""

        return self.collection.count()

    def clear(self) -> None:
        """Remove the collection and reset its cached reference."""

        try:
            self.client.delete_collection(
                self.settings.chroma_collection_chunks
            )

        except Exception:
            pass

        self._collection = None

        logger.warning(
            "Vector store cleared: collection deleted"
        )
















def _split_csv(value: str) -> list[str]:
    """Convert comma-separated metadata into a list."""

    if not value:
        return []

    return [
        item for item in value.split(",") if item
    ]