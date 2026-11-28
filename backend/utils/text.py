"""
Dynamic GraphRAG — Text Utilities

Shared helpers for text cleaning and normalization across the pipeline.
"""

from __future__ import annotations

import re
import unicodedata


def clean_text(text: str) -> str:
    """
    Normalize whitespace and remove control characters.

    - Replace consecutive whitespace with single spaces.
    - Remove non-printable control characters while preserving newlines.
    - Remove leading and trailing whitespace.
    """

    # Remove control characters except newline and tab
    text = "".join(
        ch
        for ch in text
        if ch in ("\n", "\t")
        or not unicodedata.category(ch).startswith("C")
    )

    # Normalize whitespace while preserving newlines
    text = re.sub(
        r"[^\S\n]+", " ", text
    )

    # Limit consecutive newlines to two
    text = re.sub(
        r"\n{3,}", "\n\n", text
    )

    return text.strip()


def truncate(text: str, max_length: int = 200) -> str:
    """
    Truncate text to the specified maximum length,
    appending '…' when necessary.
    """

    if len(text) <= max_length:
        return text

    return text[:max_length - 1] + "…"