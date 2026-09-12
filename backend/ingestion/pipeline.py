"""
Dynamic GraphRAG — Ingestion & Extraction Orchestrator

Coordinates the document-to-triplet flow:
    Input File / Text -> Parse -> Chunk -> Entities -> Normalize -> Relations
"""

from __future__ import annotations

from backend.config import Settings
from backend.ingestion.chunker import TextChunker
from backend.ingestion.extractor import BaseEntityExtractor, LLMEntityExtractor
from backend.ingestion.normalizer import EntityNormalizer
from backend.ingestion.parser import FileParser
from backend.ingestion.relation_extractor import BaseRelationExtractor, LLMRelationExtractor
from backend.models.document import Document, DocumentChunk
from backend.models.triplet import ExtractionResult
from backend.utils.llm_client import LLMClient
from backend.utils.logging import get_logger

logger = get_logger(__name__)


def _create_default_llm(settings: Settings) -> LLMClient:
    """Instantiate the configured LLM client for default extractors."""
    return LLMClient(
        provider=settings.llm_provider,
        model=settings.llm_model,
        api_key=settings.llm_api_key,
        temperature=settings.llm_temperature,
        max_tokens=settings.llm_max_tokens,
    )


class ExtractionPipeline:
    """Runs end-to-end knowledge extraction from files or raw text into S-P-O triplets."""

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

        shared_llm = (
            _create_default_llm(settings)
            if entity_extractor is None or relation_extractor is None
            else None
        )
        self.entity_extractor: BaseEntityExtractor = (
            entity_extractor if entity_extractor is not None else LLMEntityExtractor(shared_llm)
        )
        self.relation_extractor: BaseRelationExtractor = (
            relation_extractor if relation_extractor is not None else LLMRelationExtractor(shared_llm)
        )

    def process_file(self, file_path: str) -> list[ExtractionResult]:
        """Load a file from disk and extract knowledge across all of its chunks."""
        parsed_doc = self.parser.parse(file_path)
        return self.process_document(parsed_doc)

    def process_document(self, document: Document) -> list[ExtractionResult]:
        """Split a Document into chunks and extract normalized entities and triplets."""
        doc_chunks = self.chunker.chunk_document(document)
        total_chunks = len(doc_chunks)
        logger.info("Document '%s': %d chunks queued", document.filename, total_chunks)

        chunk_results: list[ExtractionResult] = []
        for idx, doc_chunk in enumerate(doc_chunks, start=1):
            logger.info("Processing chunk %d/%d of '%s'", idx, total_chunks, document.filename)
            chunk_results.append(self.process_chunk(doc_chunk))

        entity_total = sum(item.entity_count for item in chunk_results)
        triplet_total = sum(item.triplet_count for item in chunk_results)
        logger.info(
            "Completed '%s': %d entities and %d triplets from %d chunks",
            document.filename,
            entity_total,
            triplet_total,
            total_chunks,
        )
        return chunk_results

    def process_chunk(self, chunk: DocumentChunk) -> ExtractionResult:
        """Extract normalized entities and source-tagged triplets for one chunk."""
        raw_entities = self.entity_extractor.extract(chunk.text)
        clean_entities = self.normalizer.normalize(raw_entities)
        extracted_triplets = self.relation_extractor.extract(chunk.text, clean_entities)

        for triplet in extracted_triplets:
            triplet.source_chunk_id = chunk.id
            triplet.source_doc_id = chunk.doc_id

        return ExtractionResult(
            entities=clean_entities,
            triplets=extracted_triplets,
            source_chunk_id=chunk.id,
            source_doc_id=chunk.doc_id,
        )

    def process_text(self, text: str, doc_id: str = "inline") -> list[ExtractionResult]:
        """Wrap raw text as an inline Document and run the extraction pipeline."""
        inline_doc = Document(filename="inline.txt", content=text)
        inline_doc.id = doc_id
        return self.process_document(inline_doc)
