"""
Dynamic GraphRAG — Document Parser

Reads raw files (TXT, MD, PDF) and returns Document models.
"""

from __future__ import annotations

import html
import re
from pathlib import Path

from backend.models.document import Document
from backend.utils.logging import get_logger
from backend.utils.text import clean_text


logger = get_logger(__name__)

<<<<<<< HEAD
# Supported file extensions
SUPPORTED_EXTENSIONS = {
    ".txt",
    ".md",
    ".pdf",
}
=======
# File types supported out of the box
SUPPORTED_EXTENSIONS = {".txt", ".md", ".pdf", ".docx"}


def html_to_text(raw_html: str) -> str:
    """Strip HTML scripts, styles, and tags into clean readable text."""
    text = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", raw_html)
    text = re.sub(r"(?i)<(br|p|div|li|h[1-6]|tr)[^>]*>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return clean_text(text)
>>>>>>> 64f1978924fa65699466cd818bae08dc2b072d1c


class FileParser:
    """
    Parse files into Document models.

    TXT and MD are supported natively.
    PDF parsing requires PyPDF2 as an optional dependency.
    """

    def parse(self, file_path: str | Path) -> Document:
        """Read a file and return a Document containing cleaned text."""

        path = Path(file_path).resolve()

        if not path.exists():
            raise FileNotFoundError(f"File not found: {path}")

        if not path.is_file():
            raise ValueError(f"Not a file: {path}")

        ext = path.suffix.lower()

        if ext not in SUPPORTED_EXTENSIONS:
            raise ValueError(
                f"Unsupported file type '{ext}'. "
                f"Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
            )

        logger.info(
            "Parsing file: %s (type=%s)",
            path.name,
            ext,
        )

        if ext == ".pdf":
            raw_text, page_breaks = self._parse_pdf(path)
        elif ext == ".docx":
            raw_text, page_breaks = self._parse_docx(path)
        else:
            # Handle TXT and MD as plain-text files
            raw_text, page_breaks = self._parse_text(path)

        content = clean_text(raw_text)

        doc = Document(
            filename=path.name,
            file_type=ext.lstrip("."),
            content=content,
            metadata={
                "source_path": str(path),
                "original_size_bytes": path.stat().st_size,
                "page_breaks": page_breaks,
            },
        )

        logger.info(
            "Parsed document %s: %d characters, %d pages",
            doc.filename,
            doc.char_count,
            len(page_breaks),
        )

        return doc

    def parse_directory(self, dir_path: str | Path) -> list[Document]:
        """Parse supported files from a directory without recursion."""

        dirp = Path(dir_path).resolve()

        if not dirp.is_dir():
            raise NotADirectoryError(f"Not a directory: {dirp}")

        docs: list[Document] = []

        for fpath in sorted(dirp.iterdir()):

            if (
                fpath.is_file()
                and fpath.suffix.lower() in SUPPORTED_EXTENSIONS
            ):
                try:
                    docs.append(self.parse(fpath))

                except Exception as exc:
                    logger.warning(
                        "Skipping %s: %s",
                        fpath.name,
                        exc,
                    )

        logger.info(
            "Parsed %d documents from %s",
            len(docs),
            dirp,
        )

        return docs

    # Private helper methods

    @staticmethod
    def _parse_text(path: Path) -> tuple[str, list[int]]:
        """Read text from a plain-text or Markdown file."""

        return (
            path.read_text(
                encoding="utf-8",
                errors="replace",
            ),
            [0],
        )

    @staticmethod
    def _parse_pdf(path: Path) -> tuple[str, list[int]]:
        """Extract PDF text along with the starting offsets of pages."""

        try:
            from PyPDF2 import PdfReader  # type: ignore[import-untyped]

        except ImportError as exc:
            raise ImportError(
                "PyPDF2 is required for PDF parsing. "
                "Install it with: pip install PyPDF2"
            ) from exc

        reader = PdfReader(str(path))

        pages: list[str] = []
        page_breaks: list[int] = []

        current_offset = 0

        for page in reader.pages:
            text = page.extract_text()

            if text:
                # Remove null-character artifacts
                text = text.replace("\x00", "")

                pages.append(text)
                page_breaks.append(current_offset)
<<<<<<< HEAD

                # Account for the two newline characters
                current_offset += len(text) + 2

        return "\n\n".join(pages), page_breaks
=======
                current_offset += len(text) + 2  # +2 for \n\n
                
        return "\n\n".join(pages), page_breaks

    @staticmethod
    def _parse_docx(path: Path) -> tuple[str, list[int]]:
        """Extract paragraph text from a .docx file using python-docx."""
        try:
            import docx  # type: ignore[import-untyped]
        except ImportError as exc:
            raise ImportError(
                "python-docx is required for DOCX parsing. "
                "Install it with: pip install python-docx"
            ) from exc

        doc = docx.Document(str(path))
        paragraphs = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]
        return "\n\n".join(paragraphs), [0]
>>>>>>> 64f1978924fa65699466cd818bae08dc2b072d1c
