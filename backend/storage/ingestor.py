"""
Dynamic GraphRAG — Hybrid Storage Ingestor

Coordinates extraction with dual persistence across Neo4j (entities and
relationships) and ChromaDB (chunk text and entity tags), linked by shared
``document_id``, ``chunk_id``, and entity identifiers.
"""

from __future__ import annotations

from typing import Any

from backend.ingestion.pipeline import ExtractionPipeline
from backend.models.document import Document, DocumentChunk
from backend.models.triplet import ExtractionResult
from backend.storage.graph_repository import GraphRepository
from backend.storage.vector_store import ChromaVectorStore
from backend.utils.logging import get_logger

logger = get_logger(__name__)


class HybridIngestor:
    """Stores extracted graph and vector representations for documents and chunks."""

    def __init__(
        self,
        pipeline: ExtractionPipeline,
        graph: GraphRepository,
        vectors: ChromaVectorStore,
    ) -> None:
        self.pipeline = pipeline
        self.graph = graph
        self.vectors = vectors

    def _store_chunk_extraction(
        self,
        chunk: DocumentChunk,
        extraction: ExtractionResult,
        *,
        source_name: str,
    ) -> None:
        """Write one chunk's extracted graph items and vector entry to both backends."""
        self.graph.upsert_entities(extraction.entities)
        self.graph.upsert_triplets(extraction.triplets)
        self.vectors.add_chunk(
            chunk,
            source=source_name,
            entity_ids=[entity.id for entity in extraction.entities],
            entity_names=[entity.name for entity in extraction.entities],
        )

    def ingest_document(self, document: Document) -> dict[str, Any]:
        """Chunk, extract, and persist a full Document into Neo4j and ChromaDB."""
        doc_chunks = self.pipeline.chunker.chunk_document(document)
        logger.info("Hybrid ingest started for '%s' (%d chunks)", document.filename, len(doc_chunks))

        entity_total = 0
        triplet_total = 0

        for doc_chunk in doc_chunks:
            extraction = self.pipeline.process_chunk(doc_chunk)
            self._store_chunk_extraction(doc_chunk, extraction, source_name=document.filename)
            entity_total += extraction.entity_count
            triplet_total += extraction.triplet_count

        ingest_summary = {
            "document_id": document.id,
            "filename": document.filename,
            "chunks": len(doc_chunks),
            "entities": entity_total,
            "triplets": triplet_total,
        }
        logger.info("Hybrid ingest finished: %s", ingest_summary)
        return ingest_summary

    def ingest_text(self, text: str, *, filename: str = "inline.txt") -> dict[str, Any]:
        """Create a Document from plain text and run hybrid ingestion."""
        inline_doc = Document(filename=filename, content=text)
        return self.ingest_document(inline_doc)

    def ingest_chunk(self, chunk: DocumentChunk, *, source: str = "") -> dict[str, Any]:
        """Extract knowledge from a single chunk and persist it to both stores."""
        extraction = self.pipeline.process_chunk(chunk)
        self._store_chunk_extraction(chunk, extraction, source_name=source)
        return {
            "chunk_id": chunk.id,
            "document_id": chunk.doc_id,
            "entities": extraction.entity_count,
            "triplets": extraction.triplet_count,
        }
