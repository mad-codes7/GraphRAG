from __future__ import annotations

from typing import Tuple

from backend.models.generation import EvidencePath, EvidenceSource
from backend.models.retrieval import RetrievalResult


class ContextBuilder:
    """Transforms Phase 3 RetrievalResult into structured LLM context and source mappings."""

    @staticmethod
    def build(result: RetrievalResult) -> Tuple[str, dict[str, EvidenceSource], dict[str, EvidencePath]]:
        """
        Builds the context string and authoritative evidence mappings.
        
        Returns:
            context_string: The formatted context to inject into the LLM prompt.
            source_map: Map of S# to EvidenceSource.
            path_map: Map of P# to EvidencePath.
        """
        context_parts = []
        source_map: dict[str, EvidenceSource] = {}
        path_map: dict[str, EvidencePath] = {}

        # 1. Document Context
        context_parts.append("DOCUMENT EVIDENCE:")
        if result.chunks:
            for i, chunk in enumerate(result.chunks):
                source_id = f"S{i + 1}"
                source_map[source_id] = EvidenceSource(
                    source_id=source_id,
                    document_id=chunk.document_id,
                    document_name=chunk.metadata.get("filename"),
                    chunk_id=chunk.chunk_id,
                    text=chunk.text,
                    page_start=chunk.metadata.get("page_start"),
                    page_end=chunk.metadata.get("page_end"),
                    score=chunk.score
                )
                context_parts.append(f"[{source_id}]\n{chunk.text}\n")
        else:
            context_parts.append("No document evidence found.\n")

        # 2. Graph Context
        context_parts.append("GRAPH EVIDENCE:")
        if result.paths:
            for i, path in enumerate(result.paths):
                path_id = f"P{i + 1}"
                path_map[path_id] = EvidencePath(
                    path_id=path_id,
                    path=path,
                    source_ids=list(dict.fromkeys(source.source_id for source in source_map.values()
                        if any(rel.get("source_chunk_id") == source.chunk_id for rel in path.relationships))),
                    explanation=f"{len(path.relationships)} relationship hop(s), traced to original source chunks. "
                                f"Retrieval relevance score: {path.score or 0:.2f} (not a probability).",
                )
                
                # Format path nicely: Node -[REL]-> Node
                path_str_parts = []
                for j, node in enumerate(path.nodes):
                    path_str_parts.append(node.name)
                    if j < len(path.relationships):
                        rel = path.relationships[j]
                        rel_type = rel.get("type", "UNKNOWN")
                        # Preserving direction display
                        if rel.get("source") == node.name:
                            path_str_parts.append(f"  -[{rel_type}]->  ")
                        else:
                            # In case traversal reversed the edge, though the backend retriever mapped them properly
                            path_str_parts.append(f"  <-[{rel_type}]-  ")
                
                formatted_path = "\n".join([p.strip() for p in path_str_parts if p.strip()])
                context_parts.append(f"[{path_id}]\n{formatted_path}\n")
        else:
            context_parts.append("No graph evidence found.\n")

        context_string = "\n".join(context_parts)
        return context_string, source_map, path_map
