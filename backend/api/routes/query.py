import traceback
import asyncio
import json
from threading import Event
from fastapi.responses import StreamingResponse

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
        max_tokens=max(settings.llm_max_tokens, 2048),
    )


def get_query_service(
    settings: Settings = Depends(get_settings),
    retriever: HybridRetriever = Depends(get_hybrid_retriever),
    llm_client: LLMClient = Depends(get_llm_client),
) -> QueryService:
    from backend.runtime import answer_cache
    return QueryService(settings, retriever, llm_client, cache=answer_cache)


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


@router.post("/answer/stream")
async def stream_answer(query: RetrievalQuery, service: QueryService = Depends(get_query_service)):
    """Stream progress immediately, then the complete, citation-validated answer."""
    async def events():
        queue = asyncio.Queue()
        loop = asyncio.get_running_loop()
        stopped = Event()

        def emit(kind, payload):
            if not stopped.is_set():
                loop.call_soon_threadsafe(queue.put_nowait, (kind, payload))

        def work():
            try:
                result = service.answer(query, on_progress=lambda stage: emit("progress", {"stage": stage}))
                emit("answer", result.model_dump(mode="json"))
            except Exception as exc:
                emit("error", {"detail": str(exc)})

        task = asyncio.create_task(asyncio.to_thread(work))
        try:
            yield 'event: progress\ndata: {"stage":"starting"}\n\n'
            while True:
                try:
                    kind, payload = await asyncio.wait_for(queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                yield f"event: {kind}\ndata: {json.dumps(payload)}\n\n"
                if kind in {"answer", "error"}:
                    break
        finally:
            stopped.set()
            task.cancel()
    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
