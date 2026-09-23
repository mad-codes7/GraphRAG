"""
Dynamic GraphRAG — Text Chunker

Splits document text into overlapping chunks while preserving metadata
about each chunk's position in the original document.
"""

from __future__ import annotations

from backend.models.document import Document, DocumentChunk
from backend.utils.logging import get_logger

logger = get_logger(__name__)


class TextChunker:
    """Split text into fixed-size chunks with configurable overlap.

    Parameters
    ----------
    chunk_size : int
        Target number of characters per chunk.
    chunk_overlap : int
        Number of overlapping characters between consecutive chunks.
    """

    def __init__(self, chunk_size: int = 1000, chunk_overlap: int = 200) -> None:
        if chunk_size < 50:
            raise ValueError("chunk_size must be >= 50")
        if chunk_overlap < 0:
            raise ValueError("chunk_overlap must be >= 0")
        if chunk_overlap >= chunk_size:
            raise ValueError("chunk_overlap must be less than chunk_size")
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    def chunk_document(self, document: Document) -> list[DocumentChunk]:
        """Split a Document into DocumentChunks."""
        return self.chunk_text(
            text=document.content,
            doc_id=document.id,
            base_metadata={"filename": document.filename},
            page_breaks=document.metadata.get("page_breaks"),
        )

    def chunk_text(
        self,
        text: str,
        doc_id: str = "",
        base_metadata: dict | None = None,
        page_breaks: list[int] | None = None,
    ) -> list[DocumentChunk]:
        """Split raw text into overlapping DocumentChunks.

        Tries to break at sentence boundaries when possible.
        """
        if not text.strip():
            return []

        base_metadata = base_metadata or {}
        chunks: list[DocumentChunk] = []
        step = self.chunk_size - self.chunk_overlap
        start = 0
        index = 0

        while start < len(text):
            end = min(start + self.chunk_size, len(text))
            raw_slice = text[start:end]

            # Try to break at a sentence boundary (look for last period/newline)
            if end < len(text):
                adjusted = self._find_break_point(raw_slice)
                if adjusted:
                    end = start + len(adjusted)
                    raw_slice = adjusted

            chunk_text = raw_slice.strip()
            if chunk_text:
                page_start, page_end = None, None
                if page_breaks:
                    page_start = next((i for i, b in enumerate(reversed(page_breaks)) if start >= b), 0)
                    page_start = len(page_breaks) - page_start
                    
                    end_idx = max(start, end - 1)
                    page_end = next((i for i, b in enumerate(reversed(page_breaks)) if end_idx >= b), 0)
                    page_end = len(page_breaks) - page_end

                chunk = DocumentChunk(
                    doc_id=doc_id,
                    text=chunk_text,
                    chunk_index=index,
                    char_start=start,
                    char_end=end,
                    page_start=page_start,
                    page_end=page_end,
                    metadata=base_metadata.copy(),
                )
                chunks.append(chunk)
                index += 1

            # Advance by step, but at least 1 char to avoid infinite loop
            start += max(step, 1)

        logger.debug(
            "Chunked %d chars into %d chunks (size=%d, overlap=%d)",
            len(text),
            len(chunks),
            self.chunk_size,
            self.chunk_overlap,
        )
        return chunks

    # ── Private helpers ──────────────────────────────────────

    @staticmethod
    def _find_break_point(text: str) -> str | None:
        """Try to find a sentence boundary near the end of the text.

        Returns the text truncated at the boundary, or None if no good
        boundary is found in the last 20% of the text.
        """
        min_pos = int(len(text) * 0.8)  # don't look too far back

        # Prefer paragraph break, then sentence-ending punctuation
        for delim in ("\n\n", ".\n", ". ", "!\n", "! ", "?\n", "? ", "\n"):
            pos = text.rfind(delim, min_pos)
            if pos != -1:
                return text[: pos + len(delim)]

        return None
