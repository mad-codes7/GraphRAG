"""
Dynamic GraphRAG — Retrieval API Routes
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from backend.config import Settings, get_settings
from backend.models.retrieval import RetrievalQuery, RetrievalResult
from backend.retrieval.retriever import HybridRetriever
from backend.storage.chroma_client import ChromaClient
from backend.storage.chroma_repo import ChromaRepository
from backend.storage.neo4j_client import Neo4jClient
from backend.storage.neo4j_repo import Neo4jRepository
from backend.ingestion.extractor import BaseEntityExtractor, LLMEntityExtractor
from backend.utils.llm_client import LLMClient


router = APIRouter(prefix="/query", tags=["Retrieval"])


def get_chroma_repo(settings: Settings = Depends(get_settings)) -> ChromaRepository:
    client = ChromaClient(settings)
    return ChromaRepository(client)


def get_neo4j_repo(settings: Settings = Depends(get_settings)) -> Neo4jRepository:
    client = Neo4jClient(settings)
    # The client connects automatically when a session is requested.
    return Neo4jRepository(client)


def get_entity_extractor(settings: Settings = Depends(get_settings)) -> BaseEntityExtractor:
    llm = LLMClient(
        provider=settings.llm_provider,
        model=settings.llm_model,
        api_key=settings.llm_api_key,
        temperature=settings.llm_temperature,
        max_tokens=settings.llm_max_tokens,
    )
    return LLMEntityExtractor(llm)


def get_hybrid_retriever(
    settings: Settings = Depends(get_settings),
    chroma_repo: ChromaRepository = Depends(get_chroma_repo),
    neo4j_repo: Neo4jRepository = Depends(get_neo4j_repo),
    entity_extractor: BaseEntityExtractor = Depends(get_entity_extractor),
) -> HybridRetriever:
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
    """Execute hybrid retrieval pipeline."""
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
            detail=f"Retrieval failed: {str(exc)}",
        )
