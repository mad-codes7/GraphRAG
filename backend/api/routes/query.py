import traceback

from fastapi import APIRouter, Depends, HTTPException

from backend.api.routes.retrieval import get_hybrid_retriever
from backend.config import Settings, get_settings
from backend.generation.query_service import QueryService
from backend.models.generation import AnswerResponse
from backend.models.retrieval import RetrievalQuery
from backend.retrieval.retriever import HybridRetriever
from backend.utils.llm_client import LLMClient

router = APIRouter(prefix="/query", tags=["Query"])


def get_llm_client(settings: Settings = Depends(get_settings)) -> LLMClient:
    return LLMClient(
        provider=settings.llm_provider,
        model=settings.llm_model,
        api_key=settings.llm_api_key,
        temperature=settings.llm_temperature,
        max_tokens=settings.llm_max_tokens,
    )


def get_query_service(
    settings: Settings = Depends(get_settings),
    retriever: HybridRetriever = Depends(get_hybrid_retriever),
    llm_client: LLMClient = Depends(get_llm_client),
) -> QueryService:
    return QueryService(settings, retriever, llm_client)


@router.post("/answer", response_model=AnswerResponse)
def answer_query(
    query: RetrievalQuery, service: QueryService = Depends(get_query_service)
) -> AnswerResponse:
    """Answers a question using explainable GraphRAG and returns structured evidence."""
    try:
        return service.answer(query)
    except ValueError as e:
        # Pydantic or validation errors
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        # Internal processing or LLM failure
        import traceback
        traceback_str = traceback.format_exc()
        print(traceback_str)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")
