"""Offline BM25 scoring and reciprocal rank fusion helpers."""

from __future__ import annotations

from collections import Counter
import math
import re

_FOLLOWUP_PRONOUNS = re.compile(r"\b(it|they|their|that|those|he|she|its)\b", re.IGNORECASE)


def terms(text: str) -> list[str]:
    """Tokenize text into lowercase alphanumeric word tokens."""
    return re.findall(r"\w+", text.casefold())


def contextual_question(question: str, history) -> str:
    """Prepend the most recent user message when a question looks like a follow-up."""
    last_user_turn = next(
        (msg.content for msg in reversed(history) if msg.role == "user" and msg.content.strip()),
        "",
    )
    needs_context = len(terms(question)) < 8 or bool(_FOLLOWUP_PRONOUNS.search(question))
    if last_user_turn and needs_context:
        return f"{last_user_turn}\n{question}"
    return question


def bm25(query: str, documents: list[dict]) -> list[dict]:
    """Rank candidate documents against a query using BM25."""
    query_tokens = set(terms(query))
    doc_term_counts = [Counter(terms(doc["document"])) for doc in documents]
    doc_count = len(doc_term_counts)
    avg_length = (sum(sum(cnt.values()) for cnt in doc_term_counts) / max(doc_count, 1)) or 1
    doc_freq = Counter(token for cnt in doc_term_counts for token in cnt)

    scored_docs = []
    for doc, term_counts in zip(documents, doc_term_counts):
        doc_length = sum(term_counts.values())
        bm25_score = 0.0
        for token in query_tokens & term_counts.keys():
            idf = math.log(1 + (doc_count - doc_freq[token] + 0.5) / (doc_freq[token] + 0.5))
            tf = term_counts[token]
            denom = tf + 1.2 * (0.25 + 0.75 * doc_length / avg_length)
            bm25_score += idf * tf * 2.2 / denom
        if bm25_score:
            scored_docs.append({**doc, "keyword_score": bm25_score})

    return sorted(scored_docs, key=lambda item: (-item["keyword_score"], item["id"]))


def fuse(vector: list[dict], keyword: list[dict], top_k: int) -> list[dict]:
    """Combine vector and keyword rankings with reciprocal rank fusion (RRF)."""
    entries_by_id: dict[str, dict] = {}
    rrf_scores: Counter[str] = Counter()
    rank_trace: dict[str, dict[str, int]] = {}

    for channel_name, channel_hits in (("vector", vector), ("keyword", keyword)):
        for rank_idx, hit in enumerate(channel_hits, start=1):
            chunk_id = hit["id"]
            entries_by_id.setdefault(chunk_id, hit)
            rrf_scores[chunk_id] += 1 / (60 + rank_idx)
            rank_trace.setdefault(chunk_id, {})[channel_name] = rank_idx

    fused_results = []
    for chunk_id, fused_score in rrf_scores.most_common(top_k):
        base_entry = entries_by_id[chunk_id]
        merged_meta = {
            **base_entry.get("metadata", {}),
            "retrieval_ranks": rank_trace[chunk_id],
        }
        fused_results.append(
            {
                **base_entry,
                "relevance_score": fused_score,
                "metadata": merged_meta,
            }
        )
    return fused_results
