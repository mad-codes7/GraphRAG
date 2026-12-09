"""
Dynamic GraphRAG — Overlapping Text Chunker

Breaks document text into overlapping chunks while tracking character offsets
and page ranges back to the source document.
"""

from __future__ import annotations

from backend.models.document import Document, DocumentChunk
from backend.utils.logging import get_logger

logger = get_logger(__name__)

_BOUNDARY_DELIMITERS = ("\n\n", ".\n", ". ", "!\n", "! ", "?\n", "? ", "\n")


class TextChunker:
    """Segments text into bounded, overlapping DocumentChunk objects."""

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
        """Split a Document instance into indexed DocumentChunk items."""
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
        """Split raw text into overlapping chunks aligned near sentence boundaries."""
        if not text.strip():
            return []

        shared_meta = base_metadata or {}
        output_chunks: list[DocumentChunk] = []
        stride = max(self.chunk_size - self.chunk_overlap, 1)
        cursor = 0
        chunk_idx = 0
        text_len = len(text)

        while cursor < text_len:
            limit = min(cursor + self.chunk_size, text_len)
            window = text[cursor:limit]

            if limit < text_len:
                snapped = self._find_break_point(window)
                if snapped:
                    limit = cursor + len(snapped)
                    window = snapped

            cleaned = window.strip()
            if cleaned:
                first_page, last_page = self._resolve_page_span(cursor, limit, page_breaks)
                output_chunks.append(
                    DocumentChunk(
                        doc_id=doc_id,
                        text=cleaned,
                        chunk_index=chunk_idx,
                        char_start=cursor,
                        char_end=limit,
                        page_start=first_page,
                        page_end=last_page,
                        metadata=shared_meta.copy(),
                    )
                )
                chunk_idx += 1

            cursor += stride

        logger.debug(
            "Chunked %d chars into %d chunks (size=%d, overlap=%d)",
            text_len,
            len(output_chunks),
            self.chunk_size,
            self.chunk_overlap,
        )
        return output_chunks

    @staticmethod
    def _resolve_page_span(
        start_offset: int,
        end_offset: int,
        page_breaks: list[int] | None,
    ) -> tuple[int | None, int | None]:
        """Map character start/end offsets to 1-based start and end page numbers."""
        if not page_breaks:
            return None, None

        total_pages = len(page_breaks)
        start_rev = next((i for i, pos in enumerate(reversed(page_breaks)) if start_offset >= pos), 0)
        end_pos = max(start_offset, end_offset - 1)
        end_rev = next((i for i, pos in enumerate(reversed(page_breaks)) if end_pos >= pos), 0)
        return total_pages - start_rev, total_pages - end_rev

    @staticmethod
    def _find_break_point(text: str) -> str | None:
        """Locate the latest natural break within the final 20% of a slice."""
        search_floor = int(len(text) * 0.8)
        for marker in _BOUNDARY_DELIMITERS:
            found_at = text.rfind(marker, search_floor)
            if found_at != -1:
                return text[: found_at + len(marker)]
        return None
