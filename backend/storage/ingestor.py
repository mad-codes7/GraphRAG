"""
Dynamic GraphRAG — Hybrid Ingestor

Ties the Phase 1 extraction pipeline to the Phase 2 storage layer,
persisting the *same* chunk into both back-ends and preserving the
shared identifiers that let them be joined later:

    Document
       │  (Phase 1: chunk → extract entities + triplets)
       ▼
    ┌──────────────┐        ┌──────────────┐
    │    Neo4j     │        │   ChromaDB   │
    │  entities +  │◄──────►│  chunk text  │
    │ relationships│  chunk_id / doc_id /  │
    └──────────────┘  entity ids           │
                             └──────────────┘

The graph stores relationships stamped with ``source_chunk_id`` /
``source_doc_id``; the vector store stores each chunk stamped with the
ids of the entities extracted from it. Neither system is standalone —
they are joinable through ``document_id``, ``chunk_id`` and entity ids.
"""

from __future__ import annotations

from typing import Any

from backend.ingestion.pipeline import ExtractionPipeline
from backend.models.document import Document, DocumentChunk
from backend.storage.graph_repository import GraphRepository
from backend.storage.vector_store import ChromaVectorStore
from backend.utils.logging import get_logger

logger = get_logger(__name__)


class HybridIngestor:
    """Persist extracted knowledge into Neo4j *and* ChromaDB together."""

    def __init__(
        self,
        pipeline: ExtractionPipeline,
        graph: GraphRepository,
        vectors: ChromaVectorStore,
    ) -> None:
        self.pipeline = pipeline
        self.graph = graph
        self.vectors = vectors

    def ingest_document(self, document: Document) -> dict[str, Any]:
        """Chunk, extract, and store one document across both back-ends.

        Returns a summary dict with counts of chunks / entities /
        triplets stored.
        """
        chunks = self.pipeline.chunker.chunk_document(document)
        logger.info("Hybrid ingest '%s': %d chunk(s)", document.filename, len(chunks))

        total_entities = 0
        total_triplets = 0

        for chunk in chunks:
            result = self.pipeline.process_chunk(chunk)

            # 1) Graph: entities + relationships (idempotent MERGE).
            self.graph.upsert_entities(result.entities)
            self.graph.upsert_triplets(result.triplets)

            # 2) Vector store: the chunk text, tagged with the entities
            #    that were extracted from it (shared identifiers).
            self.vectors.add_chunk(
                chunk,
                source=document.filename,
                entity_ids=[e.id for e in result.entities],
                entity_names=[e.name for e in result.entities],
            )

            total_entities += result.entity_count
            total_triplets += result.triplet_count

        summary = {
            "document_id": document.id,
            "filename": document.filename,
            "chunks": len(chunks),
            "entities": total_entities,
            "triplets": total_triplets,
        }
        logger.info("Hybrid ingest complete: %s", summary)
        return summary

    def ingest_text(self, text: str, *, filename: str = "inline.txt") -> dict[str, Any]:
        """Convenience wrapper: build a Document from raw text and ingest it."""
        doc = Document(filename=filename, content=text)
        return self.ingest_document(doc)

    def ingest_chunk(self, chunk: DocumentChunk, *, source: str = "") -> dict[str, Any]:
        """Extract from and store a single pre-built chunk."""
        result = self.pipeline.process_chunk(chunk)
        self.graph.upsert_entities(result.entities)
        self.graph.upsert_triplets(result.triplets)
        self.vectors.add_chunk(
            chunk,
            source=source,
            entity_ids=[e.id for e in result.entities],
            entity_names=[e.name for e in result.entities],
        )
        return {
            "chunk_id": chunk.id,
            "document_id": chunk.doc_id,
            "entities": result.entity_count,
            "triplets": result.triplet_count,
        }
