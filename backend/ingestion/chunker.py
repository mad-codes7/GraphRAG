"""
Dynamic GraphRAG — Text Chunker

Splits document text into overlapping chunks while preserving metadata
about each chunk's position in the original document.
"""

ffrom __future__ import annotations

from backend.models.document import Document, DocumentChunk
from backend.utils.logging import get_logger

logger = get_logger(__name__)


class TextChunker:

    def __init__(
        self,
        chunk_size: int = 1000,
        chunk_overlap: int = 200
    ) -> None:

        if chunk_size < 50:
            raise ValueError("chunk_size must be >= 50")

        if chunk_overlap < 0:
            raise ValueError("chunk_overlap must be >= 0")

        if chunk_overlap >= chunk_size:
            raise ValueError("chunk_overlap must be less than chunk_size")

        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    def chunk_document(
        self,
        document: Document
    ) -> list[DocumentChunk]:

        return self.chunk_text(
            text=document.content,
            doc_id=document.id,
            base_metadata={"filename": document.filename},
            page_breaks=document.metadata.get("page_breaks")
        )

    def chunk_text(
        self,
        text: str,
        doc_id: str = "",
        base_metadata: dict | None = None,
        page_breaks: list[int] | None = None
    ) -> list[DocumentChunk]:

        if not text.strip():
            return []

        base_metadata = base_metadata or {}

        chunks: list[DocumentChunk] = []

        start = 0
        index = 0

        while start < len(text):

            end = min(start + self.chunk_size, len(text))
            raw_slice = text[start:end]

            # Find a suitable sentence boundary
            if end < len(text):

                adjusted = self._find_break_point(raw_slice)

                if adjusted:
                    end = start + len(adjusted)
                    raw_slice = adjusted

            chunk_text = raw_slice.strip()

            if chunk_text:

                page_start = None
                page_end = None

                # Identify source page numbers
                if page_breaks:

                    page_start = max(
                        1,
                        sum(start >= boundary for boundary in page_breaks)
                    )

                    end_index = max(start, end - 1)

                    page_end = max(
                        1,
                        sum(end_index >= boundary for boundary in page_breaks)
                    )

                # Create document chunk
                chunk = DocumentChunk(
                    doc_id=doc_id,
                    text=chunk_text,
                    chunk_index=index,
                    char_start=start,
                    char_end=end,
                    page_start=page_start,
                    page_end=page_end,
                    metadata=base_metadata.copy()
                )

                chunks.append(chunk)
                index += 1

            # Stop after processing the final chunk
            if end == len(text):
                break

            # Move forward while maintaining overlap
            start = max(start + 1, end - self.chunk_overlap)

        logger.debug(
            "Chunked %d characters into %d chunks "
            "(size=%d, overlap=%d)",
            len(text),
            len(chunks),
            self.chunk_size,
            self.chunk_overlap
        )

        return chunks

    @staticmethod
    def _find_break_point(text: str) -> str | None:

        min_pos = int(len(text) * 0.8)

        delimiters = (
            "\n\n",
            ".\n",
            ". ",
            "!\n",
            "! ",
            "?\n",
            "? ",
            "\n"
        )

        # Search for a natural text boundary
        for delimiter in delimiters:

            position = text.rfind(delimiter, min_pos)

            if position != -1:
                return text[:position + len(delimiter)]

        return None