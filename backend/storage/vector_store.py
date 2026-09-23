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
from backend.storage.embeddings import EmbeddingProvider, create_embedding_provider
from backend.utils.logging import get_logger

logger = get_logger(__name__)


class _ChromaEmbeddingAdapter:
    """Adapt an :class:`EmbeddingProvider` to Chroma's ``EmbeddingFunction``.

    Chroma calls the function with a list of documents on insert and a
    list of queries on search; we route documents through
    :meth:`EmbeddingProvider.embed_texts` and single queries through
    :meth:`EmbeddingProvider.embed_query`.
    """

    def __init__(self, provider: EmbeddingProvider) -> None:
        self._provider = provider

    def __call__(self, input: list[str]) -> list[list[float]]:  # noqa: A002 - Chroma API name
        return self._provider.embed_texts(list(input))

    @staticmethod
    def name() -> str:
        return "graphrag_embedding_provider"

    def get_config(self) -> dict[str, Any]:
        return {"provider": self._provider.name, "dimension": self._provider.dimension}

    @classmethod
    def build_from_config(cls, config: dict[str, Any]) -> "_ChromaEmbeddingAdapter":  # pragma: no cover
        # Only invoked if Chroma rehydrates an EF from persisted config,
        # which we avoid by always passing the adapter explicitly. Fall
        # back to a deterministic offline provider so loading never fails.
        from backend.storage.embeddings import HashingEmbeddingProvider

        return cls(HashingEmbeddingProvider())


class ChromaVectorStore:
    """Persist and search document chunks in ChromaDB."""

    def __init__(
        self,
        settings: Settings,
        embedding_provider: EmbeddingProvider | None = None,
        *,
        in_memory: bool = False,
    ) -> None:
        self.settings = settings
        self.provider = embedding_provider or create_embedding_provider(settings)
        self._ef = _ChromaEmbeddingAdapter(self.provider)
        self._in_memory = in_memory
        self._client: Any | None = None
        self._collection: Any | None = None

    # ── Client / collection ──────────────────────────────────

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = self._create_client()
        return self._client

    def _create_client(self) -> Any:
        try:
            import chromadb  # type: ignore[import-not-found]
        except ImportError as exc:  # pragma: no cover - env guard
            raise StorageError(
                "The 'chromadb' package is required. Install with: pip install chromadb"
            ) from exc

        if self._in_memory:
            logger.info("Creating in-memory ChromaDB client")
            return chromadb.EphemeralClient()

        persist_path = str(self.settings.chroma_persist_path)
        logger.info("Creating persistent ChromaDB client at %s", persist_path)
        return chromadb.PersistentClient(path=persist_path)

    @property
    def collection(self) -> Any:
        if self._collection is None:
            self._collection = self.init_collection()
        return self._collection

    def init_collection(self) -> Any:
        """Get-or-create the chunk collection with our embedding function."""
        try:
            coll = self.client.get_or_create_collection(
                name=self.settings.chroma_collection_chunks,
                embedding_function=self._ef,
                metadata={"hnsw:space": "cosine"},
            )
        except Exception as exc:
            raise StorageError(f"Failed to init Chroma collection: {exc}") from exc
        logger.debug(
            "Chroma collection '%s' ready (%d docs)",
            self.settings.chroma_collection_chunks,
            coll.count(),
        )
        return coll

    # ── Writes ───────────────────────────────────────────────

    def add_chunk(
        self,
        chunk: DocumentChunk,
        *,
        source: str = "",
        entity_ids: list[str] | None = None,
        entity_names: list[str] | None = None,
    ) -> None:
        """Insert (or overwrite) a single chunk."""
        self.add_chunks(
            [chunk],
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
        """Upsert many chunks. Keyed by ``chunk.id`` so re-ingest is idempotent.

        Parameters
        ----------
        sources, entity_ids, entity_names
            Optional per-chunk metadata keyed by ``chunk.id``.
        """
        if not chunks:
            return 0

        sources = sources or {}
        entity_ids = entity_ids or {}
        entity_names = entity_names or {}

        ids: list[str] = []
        documents: list[str] = []
        metadatas: list[dict[str, Any]] = []

        for chunk in chunks:
            ids.append(chunk.id)
            documents.append(chunk.text)
            metadatas.append(
                {
                    "chunk_id": chunk.id,
                    "document_id": chunk.doc_id,
                    "chunk_index": chunk.chunk_index,
                    "source": sources.get(chunk.id, chunk.metadata.get("source", "")),
                    "entity_ids": ",".join(entity_ids.get(chunk.id, [])),
                    "entity_names": ",".join(entity_names.get(chunk.id, [])),
                }
            )

        try:
            # upsert => idempotent on chunk_id (re-ingesting overwrites).
            self.collection.upsert(ids=ids, documents=documents, metadatas=metadatas)
        except Exception as exc:
            raise StorageError(f"Chroma upsert failed: {exc}") from exc

        logger.info("Upserted %d chunk(s) into vector store", len(ids))
        return len(ids)

    # ── Reads ────────────────────────────────────────────────

    def similarity_search(
        self,
        query: str,
        top_k: int = 5,
        where: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Return the ``top_k`` most similar chunks to *query*.

        Each result carries the text, its metadata (including the shared
        ``chunk_id`` / ``document_id`` / entity references), and a
        similarity score in ``[0, 1]`` (``1 - cosine_distance``).
        """
        try:
            query_embedding = self.provider.embed_query(query)
            res = self.collection.query(
                query_embeddings=[query_embedding],
                n_results=top_k,
                where=where or None,
                include=["documents", "metadatas", "distances"],
            )
        except Exception as exc:
            raise StorageError(f"Chroma query failed: {exc}") from exc

        out: list[dict[str, Any]] = []
        ids = (res.get("ids") or [[]])[0]
        docs = (res.get("documents") or [[]])[0]
        metas = (res.get("metadatas") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]

        for i in range(len(ids)):
            distance = dists[i] if i < len(dists) else None
            score = (1.0 - distance) if distance is not None else None
            meta = metas[i] if i < len(metas) else {}
            out.append(
                {
                    "chunk_id": meta.get("chunk_id", ids[i]),
                    "document_id": meta.get("document_id", ""),
                    "text": docs[i] if i < len(docs) else "",
                    "source": meta.get("source", ""),
                    "entity_ids": _split_csv(meta.get("entity_ids", "")),
                    "entity_names": _split_csv(meta.get("entity_names", "")),
                    "score": score,
                    "distance": distance,
                }
            )
        return out

    def get_by_chunk_id(self, chunk_id: str) -> dict[str, Any] | None:
        """Fetch a single stored chunk by its id, or ``None``."""
        res = self.collection.get(ids=[chunk_id], include=["documents", "metadatas"])
        ids = res.get("ids") or []
        if not ids:
            return None
        meta = (res.get("metadatas") or [{}])[0]
        doc = (res.get("documents") or [""])[0]
        return {
            "chunk_id": ids[0],
            "document_id": meta.get("document_id", ""),
            "text": doc,
            "source": meta.get("source", ""),
            "entity_ids": _split_csv(meta.get("entity_ids", "")),
            "entity_names": _split_csv(meta.get("entity_names", "")),
        }

    def count(self) -> int:
        """Return the number of stored chunks."""
        return self.collection.count()

    def clear(self) -> None:
        """Delete the collection and reset. Destructive; used for tests."""
        try:
            self.client.delete_collection(self.settings.chroma_collection_chunks)
        except Exception:  # collection may not exist yet
            pass
        self._collection = None
        logger.warning("Vector store cleared: collection deleted")


def _split_csv(value: str) -> list[str]:
    """Split a comma-joined metadata string into a clean list."""
    if not value:
        return []
    return [part for part in value.split(",") if part]
