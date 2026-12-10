"""Render citation highlights onto an in-memory copy of an original PDF."""

from __future__ import annotations

from difflib import SequenceMatcher
from pathlib import Path
import re
import unicodedata

import pymupdf

_STOP_WORDS = set(
    "a an the is are was were be been being to of in on at for from with by "
    "and or that this these those it its as what which who how will would can "
    "could should do does did have has had only said tell me about compared than".split()
)


def _tokens(text: str) -> list[str]:
    """Normalize Unicode text and extract lowercase word tokens."""
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return re.findall(r"\w+", normalized)


def _stem_token(token: str) -> str:
    """Apply lightweight plural stemming for keyword matching."""
    if token.endswith("ies"):
        return token[:-3] + "y"
    if token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _focus_tokens(text: str) -> set[str]:
    """Return stemmed content tokens excluding common stop words."""
    return {_stem_token(tok) for tok in _tokens(text) if tok not in _STOP_WORDS}


def select_citation_passage(text: str, question: str = "", claim: str = "") -> str:
    """Pick the single source sentence that best supports the question and claim."""
    if not question.strip() and not claim.strip():
        return text

    q_focus = _focus_tokens(question)
    c_focus = _focus_tokens(claim)

    # Split paragraphs/headings first, then sentence boundaries.
    sections = re.split(r"\n\s*\n|\n(?=[A-Z][^\n.!?]{0,100}:)", text)
    candidate_sentences = [
        line
        for section in sections
        for line in re.split(
            r"(?<=[.!?])\s+|(?<!\w)\d+\.\s*(?=[A-Z])",
            re.sub(r"\s+", " ", section).strip(),
        )
    ]

    scored: list[tuple[float, str]] = []
    for raw_sentence in candidate_sentences:
        candidate = raw_sentence.strip()
        if not candidate or candidate.endswith(":") or re.search(r":\s*\d+\.$", candidate):
            continue

        # Strip attached section headings when the trailing clause is substantial.
        if ":" in candidate:
            trailing = candidate.rsplit(":", 1)[1].strip()
            if len(_tokens(trailing)) >= 5:
                candidate = trailing

        phrase_tokens = _focus_tokens(candidate)
        if not phrase_tokens:
            continue

        q_hits = len(phrase_tokens & q_focus)
        c_hits = len(phrase_tokens & c_focus)
        if q_hits == 0 and c_hits < 2:
            continue

        # Favor question-topic matches while normalizing by length so ties stay deterministic.
        relevance = (
            4 * q_hits / max(1, len(q_focus))
            + 2 * c_hits / max(1, len(c_focus))
            + c_hits / len(phrase_tokens)
        )
        scored.append((relevance, candidate))

    return max(scored, key=lambda entry: entry[0])[1] if scored else ""


def highlight_pdf(
    path: Path,
    text: str,
    page_start: int | None = None,
    page_end: int | None = None,
) -> tuple[bytes, int, int, float]:
    """Highlight matching evidence words on an in-memory PDF copy.

    Returns ``(pdf_bytes, matched_word_count, first_page, scroll_top)``.
    """
    target_tokens = _tokens(text)
    with pymupdf.open(path) as pdf_doc:
        fallback_page = max(1, min(page_start or 1, len(pdf_doc)))

        def locate_matches(page_indices: range) -> dict[int, set[tuple[float, ...]]]:
            doc_tokens: list[str] = []
            word_boxes: list[tuple[int, tuple[float, ...]]] = []
            for page_idx in page_indices:
                for word_info in pdf_doc[page_idx].get_text("words", sort=True):
                    sub_tokens = _tokens(word_info[4])
                    doc_tokens.extend(sub_tokens)
                    word_boxes.extend([(page_idx, tuple(word_info[:4]))] * len(sub_tokens))

            if not target_tokens or not doc_tokens:
                return {}

            blocks = SequenceMatcher(None, target_tokens, doc_tokens, autojunk=False).get_matching_blocks()
            min_span = min(5, len(target_tokens))
            kept_blocks = [blk for blk in blocks if blk.size >= min_span]
            if sum(blk.size for blk in kept_blocks) < min(8, len(target_tokens)):
                return {}

            page_hits: dict[int, set[tuple[float, ...]]] = {}
            for blk in kept_blocks:
                for page_idx, rect in word_boxes[blk.b : blk.b + blk.size]:
                    page_hits.setdefault(page_idx, set()).add(rect)
            return page_hits

        hint_start = fallback_page - 1
        hint_end = min(max(page_end or fallback_page, fallback_page), len(pdf_doc))
        matched_rects = locate_matches(range(hint_start, hint_end))
        if not matched_rects and (hint_start != 0 or hint_end != len(pdf_doc)):
            matched_rects = locate_matches(range(len(pdf_doc)))

        for page_idx, rects in matched_rects.items():
            pdf_page = pdf_doc[page_idx]
            ordered_quads = [
                pymupdf.Rect(rect).quad for rect in sorted(rects, key=lambda r: (r[1], r[0]))
            ]
            for quad in ordered_quads:
                pdf_page.draw_quad(quad, color=None, fill=(1, 0.82, 0.1), fill_opacity=0.35, overlay=True)

        match_count = sum(len(rects) for rects in matched_rects.values())
        first_page = min(matched_rects) + 1 if matched_rects else fallback_page
        scroll_top = (
            max(0, min(rect[1] for rect in matched_rects[first_page - 1]) - 48)
            if matched_rects
            else 0
        )
        return pdf_doc.tobytes(garbage=3, deflate=True), match_count, first_page, scroll_top
