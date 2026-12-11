"""
Dynamic GraphRAG — Retrieval Models

Defines the core data structures for Hybrid Retrieval.
"""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from backend.models.triplet import Entity, Triplet


class ChatMessage(BaseModel):
    """A single turn in conversation history."""
    role: Literal["user", "assistant"]
    content: str


class RetrievalQuery(BaseModel):
    """The incoming query request."""
    question: str
    top_k: Optional[int] = Field(default=None, ge=1, le=50)
    hops: Optional[int] = Field(default=None, ge=1, le=5)
    document_ids: Optional[list[str]] = Field(default=None)
    chat_history: list[ChatMessage] = Field(default_factory=list)


class RetrievalChunk(BaseModel):
    """A semantic chunk retrieved from ChromaDB."""
    chunk_id: str
    document_id: str
    text: str
    score: Optional[float] = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    entities: list[dict[str, Any]] = Field(default_factory=list)


class SeedEntity(BaseModel):
    """An entity identified as a starting point for graph traversal."""
    name: str
    entity_type: Optional[str] = None
    source: str  # e.g., "query", "retrieved_chunk"


class GraphPath(BaseModel):
    """An ordered path traversing through the knowledge graph."""
    nodes: list[Entity]
    relationships: list[dict[str, Any]]  # Richer representations of predicates (type, properties)
    hops: int
    score: Optional[float] = None


class Subgraph(BaseModel):
    """The localized graph context relevant to the query."""
    nodes: list[Entity] = Field(default_factory=list)
    relationships: list[Triplet] = Field(default_factory=list)
    paths: list[GraphPath] = Field(default_factory=list)
    document_names: dict[str, str] = Field(default_factory=dict)


class RetrievalTrace(BaseModel):
    """Observability trace of the retrieval pipeline."""
    query: str
    vector_search: dict[str, Any]
    candidate_entities: list[str]
    resolved_seed_entities: list[str]
    graph_traversal: dict[str, Any]
    pruning: dict[str, Any]
    paths_found: int
    paths_returned: int


class RetrievalResult(BaseModel):
    """The final assembled context package."""
    query: RetrievalQuery
    chunks: list[RetrievalChunk]
    seed_entities: list[SeedEntity]
    paths: list[GraphPath]
    subgraph: Subgraph
    trace: RetrievalTrace
