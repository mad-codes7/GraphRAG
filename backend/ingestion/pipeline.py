"""
Dynamic GraphRAG — Extraction Pipeline

Orchestrates the full Phase 1 flow:

    Document → Parse → Chunk → Extract Entities → Extract Relations
    → Normalize → Validate → ExtractionResult
"""

from __future__ import annotations

from backend.config import Settings
from backend.ingestion.chunker import TextChunker
from backend.ingestion.extractor import BaseEntityExtractor, LLMEntityExtractor
from backend.ingestion.normalizer import EntityNormalizer
from backend.ingestion.parser import FileParser
from backend.ingestion.relation_extractor import BaseRelationExtractor, LLMRelationExtractor
from backend.models.document import Document, DocumentChunk
from backend.models.triplet import ExtractionResult, Triplet
from backend.utils.llm_client import LLMClient
from backend.utils.logging import get_logger

logger = get_logger(__name__)


class ExtractionPipeline:
    """End-to-end extraction pipeline: file → validated S-P-O triplets.

    Parameters
    ----------
    settings : Settings
        Application configuration (provides LLM keys, chunk sizes, etc.).
    entity_extractor : BaseEntityExtractor | None
        Custom entity extractor. If *None*, an LLM-based one is created.
    relation_extractor : BaseRelationExtractor | None
        Custom relation extractor. If *None*, an LLM-based one is created.
    """

    def __init__(
        self,
        settings: Settings,
        entity_extractor: BaseEntityExtractor | None = None,
        relation_extractor: BaseRelationExtractor | None = None,
    ) -> None:
        self.settings = settings
        self.parser = FileParser()
        self.chunker = TextChunker(
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
        )
        self.normalizer = EntityNormalizer()

        # Build LLM client for default extractors
        if entity_extractor is None or relation_extractor is None:
            llm = LLMClient(
                provider=settings.llm_provider,
                model=settings.llm_model,
                api_key=settings.llm_api_key,
                temperature=settings.llm_temperature,
                max_tokens=settings.llm_max_tokens,
            )

        self.entity_extractor: BaseEntityExtractor = entity_extractor or LLMEntityExtractor(llm)
        self.relation_extractor: BaseRelationExtractor = relation_extractor or LLMRelationExtractor(llm)

    # ── Public API ───────────────────────────────────────────

    def process_file(self, file_path: str) -> list[ExtractionResult]:
        """Parse a file and run extraction on every chunk."""
        document = self.parser.parse(file_path)
        return self.process_document(document)

    def process_document(self, document: Document) -> list[ExtractionResult]:
        """Run extraction on all chunks of a Document."""
        chunks = self.chunker.chunk_document(document)
        logger.info(
            "Document '%s': %d chunks to process",
            document.filename,
            len(chunks),
        )

        results: list[ExtractionResult] = []
        for i, chunk in enumerate(chunks):
            logger.info(
                "Processing chunk %d/%d of '%s'",
                i + 1,
                len(chunks),
                document.filename,
            )
            result = self.process_chunk(chunk)
            results.append(result)

        # Log summary
        total_entities = sum(r.entity_count for r in results)
        total_triplets = sum(r.triplet_count for r in results)
        logger.info(
            "Document '%s' complete: %d entities, %d triplets across %d chunks",
            document.filename,
            total_entities,
            total_triplets,
            len(chunks),
        )
        return results

    def process_chunk(self, chunk: DocumentChunk) -> ExtractionResult:
        """Extract entities and relations from a single chunk."""
        # Step 1: Entity extraction
        entities = self.entity_extractor.extract(chunk.text)

        # Step 2: Normalize entities
        entities = self.normalizer.normalize(entities)

        # Step 3: Relation extraction
        triplets = self.relation_extractor.extract(chunk.text, entities)

        # Step 4: Stamp source info onto triplets
        for t in triplets:
            t.source_chunk_id = chunk.id
            t.source_doc_id = chunk.doc_id

        return ExtractionResult(
            entities=entities,
            triplets=triplets,
            source_chunk_id=chunk.id,
            source_doc_id=chunk.doc_id,
        )

    def process_text(self, text: str, doc_id: str = "inline") -> list[ExtractionResult]:
        """Convenience method: chunk raw text and run extraction."""
        doc = Document(filename="inline.txt", content=text)
        doc.id = doc_id
        return self.process_document(doc)
