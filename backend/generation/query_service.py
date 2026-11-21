from __future__ import annotations

import json
import re
import hashlib
from time import perf_counter
from backend.storage.revisions import revisions

from pydantic import ValidationError

from backend.config import Settings
from backend.generation.context_builder import ContextBuilder
from backend.generation.prompt_builder import PromptBuilder
from backend.models.generation import (
    AnswerResponse,
    Claim,
    EvidencePath,
    EvidenceSource,
    GeneratedAnswer,
)
from backend.models.retrieval import RetrievalQuery
from backend.retrieval.retriever import HybridRetriever
from backend.utils.llm_client import LLMClient
from backend.utils.logging import get_logger

logger = get_logger(__name__)


class QueryService:
    """End-to-end service coordinating retrieval, context building, and LLM generation."""

    def __init__(self, settings: Settings, retriever: HybridRetriever, llm_client: LLMClient, cache=None):
        self.settings = settings
        self.retriever = retriever
        self.llm_client = llm_client
        self.cache = cache

    def answer(self, query: RetrievalQuery, on_progress=None) -> AnswerResponse:
        started = perf_counter()
        progress = on_progress or (lambda stage: None)
        if self.cache is not None:
            payload = query.model_dump()
            if payload.get("document_ids") is not None:
                payload["document_ids"] = sorted(set(payload["document_ids"]))
            key = hashlib.sha256((self.settings.model_dump_json() + json.dumps(payload, sort_keys=True)
                                  + str(revisions.generation())).encode()).hexdigest()
            response, hit = self.cache.get_or_compute(key, lambda: self._answer(query, progress))
            response.cache_hit = hit
            if hit:
                progress("cache")
        else:
            response = self._answer(query, progress)
        response.elapsed_ms = round((perf_counter() - started) * 1000, 1)
        return response

    def _answer(self, query: RetrievalQuery, progress) -> AnswerResponse:
        logger.info("Starting answering pipeline for query: %s", query.question)

        # 1. Retrieve evidence
        progress("retrieval")
        retrieval_result = self.retriever.retrieve(query)

        # 2. Build context and map authoritative evidence
        context_string, source_map, path_map = ContextBuilder.build(retrieval_result)

        # 3. Build prompt
        user_prompt = PromptBuilder.build(
            query.question,
            context_string,
            chat_history=query.chat_history,
        )
        system_prompt = PromptBuilder.SYSTEM_PROMPT

        # Require citations on factual answers, including follow-ups. Retry a
        # missing citation once using the same retrieved evidence and IDs.
        progress("generation")
        generated_answer = self._generate(user_prompt, system_prompt)
        self._validate_evidence_ids(generated_answer, source_map, path_map)
        if self._missing_citations(generated_answer) or self._missing_document_citations(generated_answer, source_map):
            if not source_map and not path_map:
                generated_answer = GeneratedAnswer(answer="this is irrelevant", claims=[])
            else:
                logger.warning("Answer omitted supporting citations or document evidence; retrying once.")
                document_requirement = (
                    "DOCUMENT EVIDENCE IS AVAILABLE. Every factual claim must cite at least "
                    "one S# source that supports it. P# graph paths alone do not satisfy "
                    "this requirement. Cite the passage containing the actual fact, not "
                    "merely a path linking entities. If the documents do not support a "
                    "claim, remove or qualify that claim; do not attach an unrelated S# ID.\n"
                    if source_map else ""
                )
                repair_prompt = user_prompt + (
                    "\n\nCITATION CORRECTION REQUIRED:\n"
                    "The previous output omitted supporting claims or evidence IDs. "
                    "Return the complete answer JSON again. Every factual claim needs "
                    "at least one CURRENT supporting evidence ID. Use S# document IDs "
                    "when the documents support the answer; use P# for graph evidence. "
                    "Remove any facts not supported by the supplied evidence. "
                    "Do not attach unrelated sources just to populate citations. "
                    "If the evidence cannot support an answer, return "
                    "{\"answer\": \"this is irrelevant\", \"claims\": []}.\n"
                    + document_requirement
                    + f"Available document IDs: {', '.join(source_map) or 'none'}\n"
                    + f"Available evidence IDs: {', '.join([*source_map, *path_map])}\n"
                    "Previous output (data to correct):\n"
                    + json.dumps(generated_answer.model_dump(), ensure_ascii=False)
                )
                generated_answer = self._generate(repair_prompt, system_prompt)
                self._validate_evidence_ids(generated_answer, source_map, path_map)
                if self._missing_citations(generated_answer):
                    raise ValueError(
                        "The model returned a factual answer without supporting citations after retry. "
                        "Please try the question again."
                    )
                if self._missing_document_citations(generated_answer, source_map):
                    raise ValueError(
                        "The model cited graph paths but omitted the supporting document evidence after retry. "
                        "Please try the question again."
                    )

        progress("validation")
        # 6. Validate evidence IDs and map back to authoritative backend objects
        validated_claims: list[Claim] = []
        valid_sources: dict[str, EvidenceSource] = {}
        valid_paths: dict[str, EvidencePath] = {}

        for claim in generated_answer.claims:
            for eid in claim.evidence_ids:
                if eid in source_map:
                    valid_sources[eid] = source_map[eid]
                elif eid in path_map:
                    valid_paths[eid] = path_map[eid]
                    for source_id in path_map[eid].source_ids:
                        valid_sources[source_id] = source_map[source_id]
                else:
                    # Strict validation: Reject claim if evidence ID is fabricated
                    logger.warning("LLM hallucinated evidence ID: %s. Rejecting claim.", eid)
                    raise ValueError(f"Hallucinated evidence ID referenced by LLM: {eid}")
            
            validated_claims.append(claim)

        # 7. Construct final AnswerResponse
        return AnswerResponse(
            query=query.question,
            answer=generated_answer.answer,
            claims=validated_claims,
            sources=list(valid_sources.values()),
            evidence_paths=list(valid_paths.values()),
            subgraph=retrieval_result.subgraph,
            retrieval_trace=retrieval_result.trace.model_dump() if hasattr(type(getattr(retrieval_result, "trace", None)), "model_dump") else {},
        )

    def _generate(self, prompt: str, system_prompt: str) -> GeneratedAnswer:
        try:
            raw_json = self.llm_client.generate_json(prompt, system_prompt)
        except Exception as exc:
            logger.error("LLM generation failed: %s", exc)
            raise RuntimeError(f"LLM generation failed: {exc}") from exc
        try:
            return GeneratedAnswer.model_validate(raw_json)
        except ValidationError as exc:
            raise ValueError(f"LLM returned invalid schema: {exc}") from exc

    @staticmethod
    def _validate_evidence_ids(answer: GeneratedAnswer, sources: dict, paths: dict) -> None:
        for claim in answer.claims:
            for eid in claim.evidence_ids:
                if eid not in sources and eid not in paths:
                    raise ValueError(f"Hallucinated evidence ID referenced by LLM: {eid}")

    @staticmethod
    def _missing_citations(answer: GeneratedAnswer) -> bool:
        # Preserve explicit abstentions, including the older insufficient-evidence
        # wording accepted by the API. Factual replies cannot use this exemption.
        abstention = re.fullmatch(
            r"this is irrelevant[.!]?|(?:the available evidence is insufficient|insufficient evidence)\b[^.!?]*[.!?]?",
            answer.answer.strip(), re.IGNORECASE,
        )
        if abstention and not answer.claims:
            return False
        return not answer.claims or any(
            not claim.text.strip() or not claim.evidence_ids for claim in answer.claims
        )

    @staticmethod
    def _missing_document_citations(answer: GeneratedAnswer, sources: dict) -> bool:
        """Require document provenance per claim when document evidence is available.

        Graph-only retrieval remains valid when there are no document chunks.
        Explicit abstentions have no factual claims and need no sources.
        """
        return bool(sources) and any(
            not any(eid in sources for eid in claim.evidence_ids)
            for claim in answer.claims
        )
