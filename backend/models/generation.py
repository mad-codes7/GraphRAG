"""
Dynamic GraphRAG — Generation & Explainability Models

Pydantic schemas for grounded answers, claim-level citations, source passages,
graph evidence paths, and the final API response payload.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from backend.models.retrieval import GraphPath, Subgraph


class Claim(BaseModel):
    """Single factual statement paired with its supporting evidence IDs."""

    text: str = Field(..., description="The factual statement or claim.")
    evidence_ids: list[str] = Field(
        default_factory=list,
        description="List of evidence IDs (e.g., 'S1', 'P1') that support this claim.",
    )


class GeneratedAnswer(BaseModel):
    """Structured JSON payload expected directly from the LLM."""

    answer: str = Field(
        ...,
        description="The full synthesized answer paragraph(s), or a clear statement of insufficient evidence.",
    )
    claims: list[Claim] = Field(
        default_factory=list,
        description="List of specific claims extracted from the answer with citations.",
    )


class EvidenceSource(BaseModel):
    """Document passage mapped to a stable S# citation identifier."""

    source_id: str = Field(..., description="Stable identifier (e.g., 'S1').")
    document_id: str = Field(..., description="The original document ID.")
    document_name: str | None = Field(default=None, description="The original document filename.")
    chunk_id: str = Field(..., description="The original chunk ID.")
    text: str = Field(..., description="The actual text of the chunk.")
    page_start: int | None = Field(default=None, description="Start page number (1-indexed).")
    page_end: int | None = Field(default=None, description="End page number (1-indexed).")
    score: float | None = Field(default=None, description="Retrieval score if available.")


class EvidencePath(BaseModel):
    """Knowledge-graph reasoning path mapped to a stable P# identifier."""

    path_id: str = Field(..., description="Stable identifier (e.g., 'P1').")
    path: GraphPath = Field(..., description="The graph path representing this evidence.")
    source_ids: list[str] = Field(default_factory=list)
    explanation: str = ""


class AnswerResponse(BaseModel):
    """Final validated response returned to the client with full provenance."""

    query: str = Field(..., description="The original user query.")
    answer: str = Field(..., description="The validated, generated answer.")
    claims: list[Claim] = Field(default_factory=list, description="Validated claims and citations.")
    sources: list[EvidenceSource] = Field(default_factory=list, description="Authoritative document evidence.")
    evidence_paths: list[EvidencePath] = Field(default_factory=list, description="Authoritative graph evidence.")
    subgraph: Subgraph = Field(..., description="The relevant graph context.")
    retrieval_trace: dict[str, Any] = Field(default_factory=dict)
    elapsed_ms: float = 0
    cache_hit: bool = False
