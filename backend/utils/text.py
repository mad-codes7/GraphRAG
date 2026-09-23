"""
Dynamic GraphRAG — Text Utilities

Shared text cleaning and normalization helpers used across the pipeline.
"""

from __future__ import annotations

import re
import unicodedata


def clean_text(text: str) -> str:
    """Normalize whitespace and strip control characters.

    - Collapses runs of whitespace into single spaces.
    - Removes non-printable control characters (keeps newlines).
    - Strips leading/trailing whitespace.
    """
    # Remove control chars except newline and tab
    text = "".join(
        ch for ch in text
        if ch in ("\n", "\t") or not unicodedata.category(ch).startswith("C")
    )
    # Collapse whitespace runs (but keep single newlines)
    text = re.sub(r"[^\S\n]+", " ", text)
    # Collapse multiple blank lines into at most two newlines
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def truncate(text: str, max_length: int = 200) -> str:
    """Truncate *text* to *max_length* characters, appending '…' if cut."""
    if len(text) <= max_length:
        return text
    return text[: max_length - 1] + "…"
