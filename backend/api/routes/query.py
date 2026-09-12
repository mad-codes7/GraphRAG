"""Dynamic GraphRAG — Query & Streaming Answer Routes."""

from __future__ import annotations

import asyncio
import json
import traceback
from threading import Event

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from backend.api.routes.retrieval import get_hybrid_retriever
from backend.config import Settings, get_settings
from backend.generation.query_service import QueryService
from backend.models.generation import AnswerResponse
from backend.models.retrieval import RetrievalQuery
from backend.retrieval.retriever import HybridRetriever
from backend.utils.llm_client import LLMClient

router = APIRouter(prefix="/query", tags=["Query"])


def get_llm_client(settings: Settings = Depends(get_settings)) -> LLMClient:
    """Create a configured LLMClient dependency for query answering."""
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
    """Provide a QueryService wired with the shared runtime answer cache."""
    from backend.runtime import answer_cache

    return QueryService(settings, retriever, llm_client, cache=answer_cache)


@router.post("/answer", response_model=AnswerResponse)
def answer_query(
    query: RetrievalQuery,
    service: QueryService = Depends(get_query_service),
) -> AnswerResponse:
    """Run grounded GraphRAG answering and return validated evidence."""
    try:
        return service.answer(query)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except Exception as exc:
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Internal server error: {exc}")


@router.post("/answer/stream")
async def stream_answer(
    query: RetrievalQuery,
    service: QueryService = Depends(get_query_service),
):
    """Stream stage progress events over SSE followed by the validated answer."""

    async def event_stream():
        event_queue: asyncio.Queue = asyncio.Queue()
        event_loop = asyncio.get_running_loop()
        cancel_flag = Event()

        def push_event(event_name: str, data: dict) -> None:
            if not cancel_flag.is_set():
                event_loop.call_soon_threadsafe(event_queue.put_nowait, (event_name, data))

        def execute_query() -> None:
            try:
                answer_result = service.answer(
                    query,
                    on_progress=lambda stage: push_event("progress", {"stage": stage}),
                )
                push_event("answer", answer_result.model_dump(mode="json"))
            except Exception as exc:
                push_event("error", {"detail": str(exc)})

        worker_task = asyncio.create_task(asyncio.to_thread(execute_query))
        try:
            yield 'event: progress\ndata: {"stage":"starting"}\n\n'
            while True:
                try:
                    event_name, data = await asyncio.wait_for(event_queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                yield f"event: {event_name}\ndata: {json.dumps(data)}\n\n"
                if event_name in {"answer", "error"}:
                    break
        finally:
            cancel_flag.set()
            worker_task.cancel()

    sse_headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    return StreamingResponse(event_stream(), media_type="text/event-stream", headers=sse_headers)
