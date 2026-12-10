"""
Dynamic GraphRAG — Hybrid Retriever

Orchestrates vector search, seed entity resolution, and knowledge graph traversal.
"""

from __future__ import annotations

import json
import re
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
        
        # Sort paths by hop count (prefer closer neighbors)
        paths = sorted(paths, key=lambda p: p.hops)

        for path in paths:
            next_nodes = unique_nodes | {node.name for node in path.nodes}
            next_relationships = unique_relationships | {str(rel) for rel in path.relationships}
            if len(next_nodes) > self.max_nodes or len(next_relationships) > self.max_relationships:
                continue
            unique_nodes, unique_relationships = next_nodes, next_relationships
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

        top_k = query.top_k or self.settings.default_top_k
        hops = query.hops or self.settings.default_k_hops

        mode = query.mode or self.settings.retrieval_mode
        if mode == 'adaptive':
            mode = 'hybrid' if re.search(r'\b(how|why|related|relationship|between|connected|compare)\b', query.question, re.I) else 'vector'
        # 1. Vector Search
        search_results = self.chroma.search_chunks(query.question, top_k=top_k) if mode != 'graph' else []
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
                    score=res.get("distance", None),
                    metadata=meta,
                    entities=entities,
                )
            )

        if mode == 'vector':
            return RetrievalResult(query=query, chunks=retrieval_chunks, seed_entities=[], paths=[], subgraph=Subgraph(), trace=RetrievalTrace(query=query.question, vector_search={'top_k': top_k, 'results_count': len(retrieval_chunks), 'mode': mode}, candidate_entities=[], resolved_seed_entities=[], graph_traversal={'hops': 0, 'nodes_examined': 0}, pruning={'input_paths': 0, 'output_paths': 0}, paths_found=0, paths_returned=0))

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

        # 3. Resolve Seed Entities against Neo4j
        seed_entities: list[SeedEntity] = []
        for name in candidate_names:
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
            paths = self.neo4j.get_k_hop_neighborhood(seed.name, k=hops)
            for path_data in paths:
                raw_nodes = path_data.get("nodes", [])
                raw_rels = path_data.get("relationships", [])
                
                # Check invariant: len(nodes) == len(relationships) + 1
                if len(raw_nodes) != len(raw_rels) + 1 or not raw_rels:
                    continue
                    
                path_nodes = [Entity(**n) for n in raw_nodes]
                
                raw_paths.append(
                    GraphPath(
                        nodes=path_nodes,
                        relationships=raw_rels,
                        hops=path_data.get("path_length", len(raw_rels))
                    )
                )

        # Deduplicate raw_paths identically
        unique_paths = []
        seen_path_keys = set()
        for p in raw_paths:
            # key based on node names and rel types sequence
            key_parts = [p.nodes[0].name]
            for i, r in enumerate(p.relationships):
                key_parts.extend([r.get("type", ""), p.nodes[i+1].name])
            key = "->".join(key_parts)
            if key not in seen_path_keys:
                seen_path_keys.add(key)
                unique_paths.append(p)

        # 5. Prune
        pruned_paths = self.pruner.prune(unique_paths)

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
                            object=sub_nodes[tgt_name]
                        )
                
        subgraph = Subgraph(
            nodes=list(sub_nodes.values()),
            relationships=list(sub_rels.values()),
            paths=pruned_paths,
        )

        # 7. Build Trace
        nodes_examined = sum(len(p.nodes) for p in raw_paths)
        trace = RetrievalTrace(
            query=query.question,
            vector_search={"top_k": top_k, "results_count": len(retrieval_chunks), "mode": mode},
            candidate_entities=list(candidate_names),
            resolved_seed_entities=[s.name for s in seed_entities],
            graph_traversal={"hops": hops, "nodes_examined": nodes_examined},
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
