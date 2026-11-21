"""Offline BM25 and reciprocal rank fusion; no additional model/API calls."""
from collections import Counter
import math
import re


def terms(text):
    return re.findall(r"\w+", text.casefold())


def contextual_question(question, history):
    recent_user = next((item.content for item in reversed(history) if item.role == "user" and item.content.strip()), "")
    followup = len(terms(question)) < 8 or re.search(r"\b(it|they|their|that|those|he|she|its)\b", question, re.I)
    return f"{recent_user}\n{question}" if recent_user and followup else question


def bm25(query, documents):
    query_terms = set(terms(query))
    counts = [Counter(terms(document["document"])) for document in documents]
    average = sum(sum(count.values()) for count in counts) / max(len(counts), 1) or 1
    frequency = Counter(term for count in counts for term in count)
    ranked = []
    for document, count in zip(documents, counts):
        length = sum(count.values())
        score = 0.0
        for term in query_terms & count.keys():
            inverse = math.log(1 + (len(counts) - frequency[term] + 0.5) / (frequency[term] + 0.5))
            score += inverse * count[term] * 2.2 / (count[term] + 1.2 * (0.25 + 0.75 * length / average))
        if score:
            ranked.append({**document, "keyword_score": score})
    return sorted(ranked, key=lambda document: (-document["keyword_score"], document["id"]))


def fuse(vector, keyword, top_k):
    candidates, scores, contributions = {}, Counter(), {}
    for channel, results in (("vector", vector), ("keyword", keyword)):
        for rank, result in enumerate(results, 1):
            identifier = result["id"]
            candidates.setdefault(identifier, result)
            scores[identifier] += 1 / (60 + rank)
            contributions.setdefault(identifier, {})[channel] = rank
    return [{**candidates[identifier], "relevance_score": score,
             "metadata": {**candidates[identifier].get("metadata", {}), "retrieval_ranks": contributions[identifier]}}
            for identifier, score in scores.most_common(top_k)]
