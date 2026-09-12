"""
Dynamic GraphRAG — Hybrid Retrieval Engine

Combines semantic/BM25 chunk search, seed entity linking, and bounded
Neo4j k-hop graph traversal.
"""

from __future__ import annotations

import json
from time import perf_counter

from backend.config import Settings
from backend.ingestion.extractor import BaseEntityExtractor
from backend.models.retrieval import (
    GraphPath,
    RetrievalChunk,
    RetrievalQuery,
    RetrievalResult,
    RetrievalTrace,
    SeedEntity,
    Subgraph,
)
from backend.models.triplet import Entity, Triplet
from backend.retrieval.ranking import contextual_question, terms
from backend.storage.chroma_repo import ChromaRepository
from backend.storage.neo4j_repo import Neo4jRepository
from backend.utils.logging import get_logger

logger = get_logger(__name__)


class BasicSubgraphPruner:
    """Caps retrieved graph paths by total distinct nodes and relationships."""

    def __init__(self, max_nodes: int = 50, max_relationships: int = 100):
        self.max_nodes = max_nodes
        self.max_relationships = max_relationships

    def prune(self, paths: list[GraphPath]) -> list[GraphPath]:
        """Keep highest-scoring, shortest paths without exceeding graph size budgets."""
        kept_nodes: set[str] = set()
        kept_edges: set[str] = set()
        selected: list[GraphPath] = []

        ordered_paths = sorted(
            paths,
            key=lambda item: (-(item.score if isinstance(item.score, (int, float)) else 0), item.hops),
        )

        for candidate in ordered_paths:
            if len(kept_nodes) >= self.max_nodes or len(kept_edges) >= self.max_relationships:
                break

            candidate_nodes = {node.name for node in candidate.nodes}
            candidate_edges = {str(rel) for rel in candidate.relationships}
            exceeds_nodes = len(kept_nodes | candidate_nodes) > self.max_nodes
            exceeds_edges = len(kept_edges | candidate_edges) > self.max_relationships
            if exceeds_nodes or exceeds_edges:
                continue

            kept_nodes.update(candidate_nodes)
            kept_edges.update(candidate_edges)
            selected.append(candidate)

        return selected


class HybridRetriever:
    """Coordinates vector/keyword chunk lookup and knowledge-graph path retrieval."""

    def __init__(
        self,
        settings: Settings,
        chroma_repo: ChromaRepository,
        neo4j_repo: Neo4jRepository,
        entity_extractor: BaseEntityExtractor,
    ):
        self.settings = settings
        self.chroma = chroma_repo
        self.neo4j = neo4j_repo
        self.entity_extractor = entity_extractor
        self.pruner = BasicSubgraphPruner()

    def _search_relevant_chunks(
        self,
        search_question: str,
        top_k: int,
        doc_ids: list[str] | None,
    ) -> tuple[list[RetrievalChunk], str]:
        """Run hybrid (or vector-only) chunk lookup and parse chunk metadata."""
        has_hybrid = callable(getattr(type(self.chroma), "hybrid_search_chunks", None))
        search_fn = self.chroma.hybrid_search_chunks if has_hybrid else self.chroma.search_chunks
        raw_hits = (
            search_fn(search_question, top_k=top_k, document_ids=doc_ids)
            if doc_ids is not None
            else search_fn(search_question, top_k=top_k)
        )

        chunks: list[RetrievalChunk] = []
        for hit in raw_hits:
            meta = hit.get("metadata", {})
            parsed_entities = []
            if "entities" in meta:
                try:
                    parsed_entities = json.loads(meta["entities"])
                except Exception:
                    pass
            chunks.append(
                RetrievalChunk(
                    chunk_id=hit.get("id", ""),
                    document_id=meta.get("doc_id", "unknown"),
                    text=hit.get("document", ""),
                    score=hit.get("relevance_score", hit.get("distance", None)),
                    metadata=meta,
                    entities=parsed_entities,
                )
            )
        mode_label = "keyword + vector rank fusion" if search_fn != self.chroma.search_chunks else "vector"
        return chunks, mode_label

    def _gather_candidate_names(
        self,
        query: RetrievalQuery,
        chunks: list[RetrievalChunk],
    ) -> set[str]:
        """Collect candidate entity names from chunks, query text, and recent history."""
        names: set[str] = set()
        for chunk in chunks:
            for ent in chunk.entities:
                if "name" in ent:
                    names.add(ent["name"])

        for ent in self.entity_extractor.extract(query.question):
            names.add(ent.name)

        if query.chat_history:
            history_snippet = " ".join(msg.content for msg in query.chat_history[-2:] if msg.content.strip())
            if history_snippet:
                for ent in self.entity_extractor.extract(history_snippet):
                    names.add(ent.name)

        return names

    def _resolve_seed_entities(
        self,
        candidate_names: set[str],
        doc_ids: list[str] | None,
    ) -> list[SeedEntity]:
        """Match up to 20 candidate entity names against Neo4j."""
        resolved: list[SeedEntity] = []
        for candidate in sorted(candidate_names)[:20]:
            matched_node = (
                self.neo4j.get_entity_by_name(candidate, document_ids=doc_ids)
                if doc_ids is not None
                else self.neo4j.get_entity_by_name(candidate)
            )
            if matched_node:
                resolved.append(
                    SeedEntity(
                        name=matched_node["name"],
                        entity_type=matched_node.get("type", "UNKNOWN"),
                        source="graph_resolution",
                    )
                )
        return resolved

    def _collect_scored_paths(
        self,
        seeds: list[SeedEntity],
        hops: int,
        doc_ids: list[str] | None,
        search_question: str,
    ) -> list[GraphPath]:
        """Traverse k-hop neighborhoods from seed nodes and compute path scores."""
        query_terms = set(terms(search_question))
        scored_paths: list[GraphPath] = []

        for seed in seeds:
            raw_paths = (
                self.neo4j.get_k_hop_neighborhood(seed.name, k=hops, document_ids=doc_ids)
                if doc_ids is not None
                else self.neo4j.get_k_hop_neighborhood(seed.name, k=hops)
            )
            for path_record in raw_paths:
                node_dicts = path_record.get("nodes", [])
                rel_dicts = path_record.get("relationships", [])
                if len(node_dicts) != len(rel_dicts) + 1 or not rel_dicts:
                    continue

                path_nodes = [Entity(**node_data) for node_data in node_dicts]
                node_terms = set(terms(" ".join(node.name for node in path_nodes)))
                overlap_count = len(query_terms & node_terms)
                avg_confidence = sum(
                    float(rel["confidence"]) if rel.get("confidence") is not None else 0.5
                    for rel in rel_dicts
                ) / len(rel_dicts)
                provenance_ratio = sum(bool(rel.get("source_chunk_id")) for rel in rel_dicts) / len(rel_dicts)
                hop_penalty = 0.15 * len(rel_dicts)

                scored_paths.append(
                    GraphPath(
                        nodes=path_nodes,
                        relationships=rel_dicts,
                        hops=path_record.get("path_length", len(rel_dicts)),
                        score=round(overlap_count + avg_confidence + provenance_ratio - hop_penalty, 4),
                    )
                )

        return scored_paths

    @staticmethod
    def _deduplicate_paths(paths: list[GraphPath]) -> list[GraphPath]:
        """Remove structurally identical paths with matching chunk provenance."""
        unique: list[GraphPath] = []
        seen_signatures: set[str] = set()

        for path in paths:
            signature_parts = [path.nodes[0].name]
            for idx, rel in enumerate(path.relationships):
                signature_parts.extend(
                    [
                        rel.get("type", ""),
                        path.nodes[idx + 1].name,
                        rel.get("source_chunk_id") or "",
                    ]
                )
            signature = "->".join(signature_parts)
            if signature not in seen_signatures:
                seen_signatures.add(signature)
                unique.append(path)

        return unique

    def _hydrate_provenance_chunks(
        self,
        paths: list[GraphPath],
        chunks: list[RetrievalChunk],
        doc_ids: list[str] | None,
    ) -> None:
        """Append missing source chunks referenced by retained graph edges."""
        existing_ids = {chunk.chunk_id for chunk in chunks}
        missing_chunk_ids = list(
            dict.fromkeys(
                rel.get("source_chunk_id")
                for path in paths
                for rel in path.relationships
                if rel.get("source_chunk_id") and rel.get("source_chunk_id") not in existing_ids
            )
        )
        if not missing_chunk_ids or not callable(getattr(type(self.neo4j), "get_chunks_by_ids", None)):
            return

        for chunk_row in self.neo4j.get_chunks_by_ids(missing_chunk_ids[:10]):
            if doc_ids is not None and chunk_row["document_id"] not in doc_ids:
                continue
            chunks.append(
                RetrievalChunk(
                    chunk_id=chunk_row["id"],
                    document_id=chunk_row["document_id"],
                    text=chunk_row["text"],
                    metadata={key: chunk_row.get(key) for key in ("filename", "page_start", "page_end")},
                )
            )

    @staticmethod
    def _build_subgraph(paths: list[GraphPath], chunks: list[RetrievalChunk]) -> Subgraph:
        """Assemble a deduplicated Subgraph from pruned paths and chunk filenames."""
        nodes_by_name: dict[str, Entity] = {}
        rels_by_key: dict[str, Triplet] = {}

        for path in paths:
            for node in path.nodes:
                nodes_by_name[node.name] = node

            for rel in path.relationships:
                src = rel.get("source")
                tgt = rel.get("target")
                rel_type = rel.get("type", "UNKNOWN")
                if not (src and tgt and src in nodes_by_name and tgt in nodes_by_name):
                    continue
                edge_key = f"{src}-[{rel_type}]->{tgt}"
                if edge_key not in rels_by_key:
                    rels_by_key[edge_key] = Triplet(
                        subject=nodes_by_name[src],
                        predicate=rel_type,
                        object=nodes_by_name[tgt],
                        source_doc_id=rel.get("source_doc_id") or "",
                        source_chunk_id=rel.get("source_chunk_id") or "",
                        confidence=float(rel["confidence"]) if rel.get("confidence") is not None else 0.5,
                    )

        doc_names = {
            chunk.document_id: chunk.metadata["filename"]
            for chunk in chunks
            if chunk.metadata.get("filename")
        }
        return Subgraph(
            nodes=list(nodes_by_name.values()),
            relationships=list(rels_by_key.values()),
            paths=paths,
            document_names=doc_names,
        )

    def retrieve(self, query: RetrievalQuery) -> RetrievalResult:
        """Execute hybrid chunk and knowledge-graph retrieval for a user query."""
        logger.info("Starting hybrid retrieval for query: %s", query.question)
        start_time = perf_counter()

        top_k = query.top_k or self.settings.default_top_k
        hops = query.hops or self.settings.default_k_hops
        doc_ids = query.document_ids

        search_question = contextual_question(query.question, query.chat_history)
        retrieval_chunks, search_mode = self._search_relevant_chunks(search_question, top_k, doc_ids)

        candidate_names = self._gather_candidate_names(query, retrieval_chunks)
        seed_entities = self._resolve_seed_entities(candidate_names, doc_ids)

        raw_paths = self._collect_scored_paths(seed_entities, hops, doc_ids, search_question)
        unique_paths = self._deduplicate_paths(raw_paths)
        pruned_paths = self.pruner.prune(unique_paths)

        self._hydrate_provenance_chunks(pruned_paths, retrieval_chunks, doc_ids)
        subgraph = self._build_subgraph(pruned_paths, retrieval_chunks)

        nodes_examined = sum(len(path.nodes) for path in raw_paths)
        trace = RetrievalTrace(
            query=query.question,
            vector_search={
                "top_k": top_k,
                "results_count": len(retrieval_chunks),
                "document_ids": doc_ids,
                "search_query": search_question,
                "mode": search_mode,
                "elapsed_ms": round((perf_counter() - start_time) * 1000, 1),
            },
            candidate_entities=list(candidate_names),
            resolved_seed_entities=[seed.name for seed in seed_entities],
            graph_traversal={"hops": hops, "nodes_examined": nodes_examined, "document_ids": doc_ids},
            pruning={"input_paths": len(unique_paths), "output_paths": len(pruned_paths)},
            paths_found=len(unique_paths),
            paths_returned=len(pruned_paths),
        )

        return RetrievalResult(
            query=query,
            chunks=retrieval_chunks,
            seed_entities=seed_entities,
            paths=pruned_paths,
            subgraph=subgraph,
            trace=trace,
        )
