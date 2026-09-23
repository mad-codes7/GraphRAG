"""
Dynamic GraphRAG — Storage Synchronizer

Bridges Phase 1 (Ingestion/Extraction) and Phase 2 (Hybrid Storage).
Takes ExtractionResult objects and pushes them to Neo4j and ChromaDB.
"""

from __future__ import annotations

from backend.models.document import Document, DocumentChunk
from backend.models.triplet import ExtractionResult
from backend.storage.chroma_repo import ChromaRepository
from backend.storage.neo4j_repo import Neo4jRepository
from backend.utils.logging import get_logger

logger = get_logger(__name__)


class StorageSynchronizer:
    """Synchronizes extracted knowledge into dual hybrid storage."""

    def __init__(
        self,
        neo4j_repo: Neo4jRepository,
        chroma_repo: ChromaRepository,
    ) -> None:
        self.neo4j = neo4j_repo
        self.chroma = chroma_repo

    def store_document(
        self,
        document: Document,
        chunks: list[DocumentChunk],
        extraction_results: list[ExtractionResult],
    ) -> None:
        """Persist a completely processed Document across Neo4j and ChromaDB."""
        if len(chunks) != len(extraction_results):
            raise ValueError(
                f"Mismatch: {len(chunks)} chunks but {len(extraction_results)} extraction results"
            )

        logger.info("Storing document '%s' to hybrid storage...", document.filename)

        # 1. Neo4j: Upsert all entities and relationships
        total_triplets = 0
        for result in extraction_results:
            for triplet in result.triplets:
                self.neo4j.upsert_triplet(triplet)
                total_triplets += 1

        # 2. ChromaDB: Upsert chunks with entities serialized in metadata
        entity_summaries = []
        for result in extraction_results:
            summary = [{"name": e.name, "type": e.type} for e in result.entities]
            entity_summaries.append(summary)

        self.chroma.upsert_chunks(chunks, extracted_entities=entity_summaries)

        logger.info(
            "Successfully synchronized doc '%s': %d chunks, %d triplets",
            document.filename,
            len(chunks),
            total_triplets,
        )
