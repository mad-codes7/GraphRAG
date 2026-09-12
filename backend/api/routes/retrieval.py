"""Dynamic GraphRAG — Hybrid Retrieval API Endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from backend.config import Settings, get_settings
from backend.ingestion.extractor import BaseEntityExtractor
from backend.models.retrieval import RetrievalQuery, RetrievalResult
from backend.retrieval.retriever import HybridRetriever
from backend.storage.chroma_repo import ChromaRepository
from backend.storage.neo4j_repo import Neo4jRepository

router = APIRouter(prefix="/query", tags=["Retrieval"])


def get_chroma_repo(settings: Settings = Depends(get_settings)) -> ChromaRepository:
    """Resolve the shared ChromaRepository instance."""
    from backend.runtime import shared_chroma

    return shared_chroma(settings.model_dump_json())


def get_neo4j_repo(settings: Settings = Depends(get_settings)) -> Neo4jRepository:
    """Resolve the shared Neo4jRepository instance."""
    from backend.runtime import shared_neo4j

    return shared_neo4j(settings.model_dump_json())


def get_entity_extractor(settings: Settings = Depends(get_settings)) -> BaseEntityExtractor:
    """Resolve the shared entity extractor instance."""
    from backend.runtime import shared_extractor

    return shared_extractor(settings.model_dump_json())


def get_hybrid_retriever(
    settings: Settings = Depends(get_settings),
    chroma_repo: ChromaRepository = Depends(get_chroma_repo),
    neo4j_repo: Neo4jRepository = Depends(get_neo4j_repo),
    entity_extractor: BaseEntityExtractor = Depends(get_entity_extractor),
) -> HybridRetriever:
    """Assemble a HybridRetriever from the configured repository dependencies."""
    return HybridRetriever(
        settings=settings,
        chroma_repo=chroma_repo,
        neo4j_repo=neo4j_repo,
        entity_extractor=entity_extractor,
    )


@router.post(
    "/retrieve",
    response_model=RetrievalResult,
    summary="Perform Hybrid Retrieval",
    description="Vector search + Graph k-hop traversal based on identified seed entities.",
)
def retrieve_knowledge(
    query: RetrievalQuery,
    retriever: HybridRetriever = Depends(get_hybrid_retriever),
) -> RetrievalResult:
    """Run hybrid retrieval over document chunks and the knowledge graph."""
    if not query.question.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Question cannot be empty.",
        )

    try:
        return retriever.retrieve(query)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Retrieval failed: {exc}",
        )
