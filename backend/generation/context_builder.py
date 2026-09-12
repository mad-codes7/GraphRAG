"""
Dynamic GraphRAG — Prompt Context Builder

Formats retrieved document chunks and graph paths into tagged [S#] and [P#]
prompt sections while retaining authoritative lookup maps.
"""

from __future__ import annotations

from typing import Tuple

from backend.models.generation import EvidencePath, EvidenceSource
from backend.models.retrieval import GraphPath, RetrievalResult


def _format_graph_path(path: GraphPath) -> str:
    """Render a multi-hop graph path into readable directional lines."""
    segments: list[str] = []
    for idx, node in enumerate(path.nodes):
        segments.append(node.name)
        if idx < len(path.relationships):
            rel = path.relationships[idx]
            rel_label = rel.get("type", "UNKNOWN")
            if rel.get("source") == node.name:
                segments.append(f"-[{rel_label}]->")
            else:
                segments.append(f"<-[{rel_label}]-")
    return "\n".join(part.strip() for part in segments if part.strip())


class ContextBuilder:
    """Converts a RetrievalResult into prompt text and validated citation maps."""

    @staticmethod
    def build(
        result: RetrievalResult,
    ) -> Tuple[str, dict[str, EvidenceSource], dict[str, EvidencePath]]:
        """Build prompt context text along with S# source and P# path lookup maps."""
        sections: list[str] = ["DOCUMENT EVIDENCE:"]
        sources_by_id: dict[str, EvidenceSource] = {}
        paths_by_id: dict[str, EvidencePath] = {}

        if result.chunks:
            for idx, chunk in enumerate(result.chunks, start=1):
                src_tag = f"S{idx}"
                sources_by_id[src_tag] = EvidenceSource(
                    source_id=src_tag,
                    document_id=chunk.document_id,
                    document_name=chunk.metadata.get("filename"),
                    chunk_id=chunk.chunk_id,
                    text=chunk.text,
                    page_start=chunk.metadata.get("page_start"),
                    page_end=chunk.metadata.get("page_end"),
                    score=chunk.score,
                )
                sections.append(f"[{src_tag}]\n{chunk.text}\n")
        else:
            sections.append("No document evidence found.\n")

        sections.append("GRAPH EVIDENCE:")
        if result.paths:
            for idx, path in enumerate(result.paths, start=1):
                path_tag = f"P{idx}"
                linked_source_ids = list(
                    dict.fromkeys(
                        src.source_id
                        for src in sources_by_id.values()
                        if any(rel.get("source_chunk_id") == src.chunk_id for rel in path.relationships)
                    )
                )
                paths_by_id[path_tag] = EvidencePath(
                    path_id=path_tag,
                    path=path,
                    source_ids=linked_source_ids,
                    explanation=(
                        f"{len(path.relationships)} relationship hop(s), traced to original source chunks. "
                        f"Retrieval relevance score: {path.score or 0:.2f} (not a probability)."
                    ),
                )
                sections.append(f"[{path_tag}]\n{_format_graph_path(path)}\n")
        else:
            sections.append("No graph evidence found.\n")

        return "\n".join(sections), sources_by_id, paths_by_id
