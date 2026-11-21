"""Add citation highlights to an in-memory copy of an original PDF."""

from difflib import SequenceMatcher
from pathlib import Path
import re
import unicodedata

import pymupdf


def _tokens(text: str) -> list[str]:
    return re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold())


_STOP_WORDS = set("a an the is are was were be been being to of in on at for from with by and or that this these those it its as what which who how will would can could should do does did have has had only said tell me about compared than".split())


def _focus_tokens(text: str) -> set[str]:
    def stem(token):
        if token.endswith("ies"):
            return token[:-3] + "y"
        if token.endswith("s") and not token.endswith("ss"):
            return token[:-1]
        return token
    return {stem(token) for token in _tokens(text) if token not in _STOP_WORDS}


def select_citation_passage(text: str, question: str = "", claim: str = "") -> str:
    """Choose one supporting source sentence rather than marking a whole chunk.

    The question's topic has priority; the cited claim breaks ties (for example,
    choosing final-round difficulty over preliminary-round difficulty). Only
    verbatim source text is ever passed to the PDF coordinate matcher.
    """
    if not question.strip() and not claim.strip():
        return text
    question_tokens, claim_tokens = _focus_tokens(question), _focus_tokens(claim)
    # Keep following section headings out of a bullet list that has no full stop.
    sections = re.split(r"\n\s*\n|\n(?=[A-Z][^\n.!?]{0,100}:)", text)
    sentences = [sentence for section in sections for sentence in re.split(
        r"(?<=[.!?])\s+|(?<!\w)\d+\.\s*(?=[A-Z])",
        re.sub(r"\s+", " ", section).strip(),
    )]
    ranked = []
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence or sentence.endswith(":") or re.search(r":\s*\d+\.$", sentence):
            continue
        # PDF extraction often attaches section headings to the next sentence.
        # Keep the supporting statement, excluding "Final Round Rules: Problem Set:".
        if ":" in sentence:
            statement = sentence.rsplit(":", 1)[1].strip()
            if len(_tokens(statement)) >= 5:
                sentence = statement
        tokens = _focus_tokens(sentence)
        if not tokens:
            continue
        query_overlap = len(tokens & question_tokens)
        claim_overlap = len(tokens & claim_tokens)
        if query_overlap == 0 and claim_overlap < 2:
            continue
        # Normalize claim overlap so unrelated neighboring rules cannot win
        # merely by being longer. Keep selection deterministic on ties.
        score = 4 * query_overlap / max(1, len(question_tokens))
        score += 2 * claim_overlap / max(1, len(claim_tokens))
        score += claim_overlap / len(tokens)
        ranked.append((score, sentence))
    return max(ranked, key=lambda item: item[0])[1] if ranked else ""


def highlight_pdf(
    path: Path, text: str, page_start: int | None = None, page_end: int | None = None,
) -> tuple[bytes, int, int, float]:
    """Return PDF bytes, matched word count, first page, and scroll position.

    Match actual indexed evidence, never generated answer text. Word coordinates
    keep highlights aligned with the original fonts and layout. Page hints are
    preferred, with a document-wide retry for older, inaccurate page metadata.
    """
    needle = _tokens(text)
    with pymupdf.open(path) as document:
        default_page = max(1, min(page_start or 1, len(document)))

        def find_matches(pages):
            tokens, locations = [], []
            for index in pages:
                for word in document[index].get_text("words", sort=True):
                    parts = _tokens(word[4])
                    tokens.extend(parts)
                    locations.extend([(index, tuple(word[:4]))] * len(parts))
            if not needle or not tokens:
                return {}
            blocks = SequenceMatcher(None, needle, tokens, autojunk=False).get_matching_blocks()
            minimum_run = min(5, len(needle))
            blocks = [block for block in blocks if block.size >= minimum_run]
            if sum(block.size for block in blocks) < min(8, len(needle)):
                return {}
            matches = {}
            for block in blocks:
                for page, rect in locations[block.b:block.b + block.size]:
                    matches.setdefault(page, set()).add(rect)
            return matches

        start = default_page - 1
        end = min(max(page_end or default_page, default_page), len(document))
        matches = find_matches(range(start, end))
        if not matches and (start != 0 or end != len(document)):
            matches = find_matches(range(len(document)))

        for page_index, rectangles in matches.items():
            page = document[page_index]
            # Paint the preview marks into page content, so native PDF viewers
            # cannot hide them via their annotation-display settings. The original
            # file, its selectable text, and existing annotations stay unchanged.
            quads = [pymupdf.Rect(rect).quad for rect in sorted(rectangles, key=lambda r: (r[1], r[0]))]
            for quad in quads:
                page.draw_quad(quad, color=None, fill=(1, 0.82, 0.1), fill_opacity=0.35, overlay=True)

        count = sum(len(rectangles) for rectangles in matches.values())
        first_page = min(matches) + 1 if matches else default_page
        # Native PDF FitH offsets are measured from the top of the visible page.
        # Leave a little context above the first mark instead of opening at page top.
        top = max(0, min(rect[1] for rect in matches[first_page - 1]) - 48) if matches else 0
        return document.tobytes(garbage=3, deflate=True), count, first_page, top
