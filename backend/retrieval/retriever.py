"""
Dynamic GraphRAG — Hybrid Retriever

Orchestrates vector search, seed entity resolution, and knowledge graph traversal.
"""

from __future__ import annotations

import json
from time import perf_counter
from backend.retrieval.ranking import contextual_question, terms
from typing import Any

from backend.config import Settings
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
from backend.ingestion.extractor import BaseEntityExtractor
from backend.storage.chroma_repo import ChromaRepository
from backend.storage.neo4j_repo import Neo4jRepository
from backend.utils.logging import get_logger

logger = get_logger(__name__)


class BasicSubgraphPruner:
    """Deterministic basic pruning logic for subgraphs."""

    def __init__(self, max_nodes: int = 50, max_relationships: int = 100):
        self.max_nodes = max_nodes
        self.max_relationships = max_relationships

    def prune(self, paths: list[GraphPath]) -> list[GraphPath]:
        """Prune paths to stay within configured limits."""
        unique_nodes = set()
        unique_relationships = set()
        pruned_paths = []
        
        # Prefer relevant, well-sourced paths, then shorter paths.
        paths = sorted(paths, key=lambda p: (-(p.score if isinstance(p.score, (int, float)) else 0), p.hops))

        for path in paths:
            # Check if this path would push us over the limit
            if (len(unique_nodes) >= self.max_nodes or 
                len(unique_relationships) >= self.max_relationships):
                break
                
            path_nodes = {node.name for node in path.nodes}
            path_relationships = {str(rel) for rel in path.relationships}
            if len(unique_nodes | path_nodes) > self.max_nodes or len(unique_relationships | path_relationships) > self.max_relationships:
                continue
            unique_nodes.update(path_nodes)
            unique_relationships.update(path_relationships)
            pruned_paths.append(path)
            
        return pruned_paths


class HybridRetriever:
    """Core retrieval pipeline combining semantic vector search and graph reasoning."""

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

    def retrieve(self, query: RetrievalQuery) -> RetrievalResult:
        logger.info("Starting hybrid retrieval for query: %s", query.question)
        started = perf_counter()

        top_k = query.top_k or self.settings.default_top_k
        hops = query.hops or self.settings.default_k_hops
        doc_ids = query.document_ids

        # 1. Vector Search
        search_question = contextual_question(query.question, query.chat_history)
        # Duck typing through the class keeps small custom repositories compatible.
        search = self.chroma.hybrid_search_chunks if callable(getattr(type(self.chroma), "hybrid_search_chunks", None)) else self.chroma.search_chunks
        if doc_ids is not None:
            search_results = search(search_question, top_k=top_k, document_ids=doc_ids)
        else:
            search_results = search(search_question, top_k=top_k)
        retrieval_chunks = []
        for res in search_results:
            meta = res.get("metadata", {})
            entities = []
            if "entities" in meta:
                try:
                    entities = json.loads(meta["entities"])
                except Exception:
                    pass
            retrieval_chunks.append(
                RetrievalChunk(
                    chunk_id=res.get("id", ""),
                    document_id=meta.get("doc_id", "unknown"),
                    text=res.get("document", ""),
                    score=res.get("relevance_score", res.get("distance", None)),
                    metadata=meta,
                    entities=entities,
                )
            )

        # 2. Extract Candidate Entities
        candidate_names = set()
        
        # From chunks
        for chunk in retrieval_chunks:
            for ent in chunk.entities:
                if "name" in ent:
                    candidate_names.add(ent["name"])
        
        # From query directly
        query_extraction = self.entity_extractor.extract(query.question)
        for ent in query_extraction:
            candidate_names.add(ent.name)

        # From recent conversation history (helps resolve follow-up pronouns like "he", "it", "that company")
        if query.chat_history:
            recent_text = " ".join(m.content for m in query.chat_history[-2:] if m.content.strip())
            if recent_text:
                for ent in self.entity_extractor.extract(recent_text):
                    candidate_names.add(ent.name)

        # 3. Resolve Seed Entities against Neo4j
        seed_entities: list[SeedEntity] = []
        for name in sorted(candidate_names)[:20]:
            if doc_ids is not None:
                node = self.neo4j.get_entity_by_name(name, document_ids=doc_ids)
            else:
                node = self.neo4j.get_entity_by_name(name)
            if node:
                seed_entities.append(
                    SeedEntity(
                        name=node["name"],
                        entity_type=node.get("type", "UNKNOWN"),
                        source="graph_resolution",
                    )
                )
                
        # 4. Graph Traversal
        raw_paths = []
        for seed in seed_entities:
            if doc_ids is not None:
                paths = self.neo4j.get_k_hop_neighborhood(seed.name, k=hops, document_ids=doc_ids)
            else:
                paths = self.neo4j.get_k_hop_neighborhood(seed.name, k=hops)
            for path_data in paths:
                raw_nodes = path_data.get("nodes", [])
                raw_rels = path_data.get("relationships", [])
                
                # Check invariant: len(nodes) == len(relationships) + 1
                if len(raw_nodes) != len(raw_rels) + 1 or not raw_rels:
                    continue
                    
                path_nodes = [Entity(**n) for n in raw_nodes]
                
                overlap = len(set(terms(search_question)) & set(terms(" ".join(n.name for n in path_nodes))))
                confidence = sum(float(rel["confidence"]) if rel.get("confidence") is not None else 0.5 for rel in raw_rels) / len(raw_rels)
                provenance = sum(bool(rel.get("source_chunk_id")) for rel in raw_rels) / len(raw_rels)
                raw_paths.append(
                    GraphPath(
                        nodes=path_nodes,
                        relationships=raw_rels,
                        hops=path_data.get("path_length", len(raw_rels)),
                        score=round(overlap + confidence + provenance - 0.15 * len(raw_rels), 4),
                    )
                )

        # Deduplicate raw_paths identically
        unique_paths = []
        seen_path_keys = set()
        for p in raw_paths:
            # key based on node names and rel types sequence
            key_parts = [p.nodes[0].name]
            for i, r in enumerate(p.relationships):
                key_parts.extend([r.get("type", ""), p.nodes[i+1].name, r.get("source_chunk_id") or ""])
            key = "->".join(key_parts)
            if key not in seen_path_keys:
                seen_path_keys.add(key)
                unique_paths.append(p)

        # 5. Prune
        pruned_paths = self.pruner.prune(unique_paths)

        # Bring graph-edge provenance back into the document evidence context.
        known_chunks = {chunk.chunk_id for chunk in retrieval_chunks}
        provenance_ids = list(dict.fromkeys(rel.get("source_chunk_id") for path in pruned_paths for rel in path.relationships
                                           if rel.get("source_chunk_id") and rel.get("source_chunk_id") not in known_chunks))
        if provenance_ids and callable(getattr(type(self.neo4j), "get_chunks_by_ids", None)):
            for chunk in self.neo4j.get_chunks_by_ids(provenance_ids[:10]):
                if doc_ids is not None and chunk["document_id"] not in doc_ids:
                    continue
                retrieval_chunks.append(RetrievalChunk(chunk_id=chunk["id"], document_id=chunk["document_id"], text=chunk["text"],
                    metadata={key: chunk.get(key) for key in ("filename", "page_start", "page_end")}))

        # 6. Build Subgraph
        sub_nodes: dict[str, Entity] = {}
        sub_rels: dict[str, Triplet] = {}
        
        for path in pruned_paths:
            for n in path.nodes:
                sub_nodes[n.name] = n
                
            for i, r in enumerate(path.relationships):
                src_name = r.get("source")
                tgt_name = r.get("target")
                rel_type = r.get("type", "UNKNOWN")
                
                if src_name and tgt_name and src_name in sub_nodes and tgt_name in sub_nodes:
                    rel_key = f"{src_name}-[{rel_type}]->{tgt_name}"
                    if rel_key not in sub_rels:
                        sub_rels[rel_key] = Triplet(
                            subject=sub_nodes[src_name],
                            predicate=rel_type,
                            object=sub_nodes[tgt_name],
                            source_doc_id=r.get("source_doc_id") or "", source_chunk_id=r.get("source_chunk_id") or "",
                            confidence=float(r["confidence"]) if r.get("confidence") is not None else 0.5,
                        )
                
        subgraph = Subgraph(
            nodes=list(sub_nodes.values()),
            relationships=list(sub_rels.values()),
            paths=pruned_paths,
            document_names={chunk.document_id: chunk.metadata["filename"] for chunk in retrieval_chunks if chunk.metadata.get("filename")},
        )

        # 7. Build Trace
        nodes_examined = sum(len(p.nodes) for p in raw_paths)
        trace = RetrievalTrace(
            query=query.question,
            vector_search={"top_k": top_k, "results_count": len(retrieval_chunks), "document_ids": doc_ids,
                           "search_query": search_question, "mode": "keyword + vector rank fusion" if search != self.chroma.search_chunks else "vector",
                           "elapsed_ms": round((perf_counter() - started) * 1000, 1)},
            candidate_entities=list(candidate_names),
            resolved_seed_entities=[s.name for s in seed_entities],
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
