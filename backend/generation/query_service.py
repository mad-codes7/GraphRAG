"""
Dynamic GraphRAG — Grounded Query Answering Service

Coordinates retrieval, context assembly, structured LLM generation, and
strict citation validation with single-pass citation repair.
"""

from __future__ import annotations

import hashlib
import json
import re
from time import perf_counter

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
from backend.storage.revisions import revisions
from backend.utils.llm_client import LLMClient
from backend.utils.logging import get_logger

logger = get_logger(__name__)

_ABSTENTION_PATTERN = re.compile(
    r"this is irrelevant[.!]?|(?:the available evidence is insufficient|insufficient evidence)\b[^.!?]*[.!?]?",
    re.IGNORECASE,
)


class QueryService:
    """Runs end-to-end retrieval, grounded generation, and citation verification."""

    def __init__(
        self,
        settings: Settings,
        retriever: HybridRetriever,
        llm_client: LLMClient,
        cache=None,
    ):
        self.settings = settings
        self.retriever = retriever
        self.llm_client = llm_client
        self.cache = cache

    def _build_cache_key(self, query: RetrievalQuery) -> str:
        """Compute a deterministic cache digest keyed by config, query, and revision state."""
        normalized_query = query.model_dump()
        if normalized_query.get("document_ids") is not None:
            normalized_query["document_ids"] = sorted(set(normalized_query["document_ids"]))
        raw_key = (
            self.settings.model_dump_json()
            + json.dumps(normalized_query, sort_keys=True)
            + str(revisions.generation())
        )
        return hashlib.sha256(raw_key.encode()).hexdigest()

    @staticmethod
    def _build_repair_prompt(
        base_prompt: str,
        previous_output: GeneratedAnswer,
        sources_by_id: dict[str, EvidenceSource],
        paths_by_id: dict[str, EvidencePath],
    ) -> str:
        """Construct a follow-up prompt asking the model to attach valid citations."""
        doc_rule = (
            "DOCUMENT EVIDENCE IS AVAILABLE. Every factual claim must cite at least "
            "one S# source that supports it. P# graph paths alone do not satisfy "
            "this requirement. Cite the passage containing the actual fact, not "
            "merely a path linking entities. If the documents do not support a "
            "claim, remove or qualify that claim; do not attach an unrelated S# ID.\n"
            if sources_by_id
            else ""
        )
        all_ids = [*sources_by_id, *paths_by_id]
        return (
            base_prompt
            + "\n\nCITATION CORRECTION REQUIRED:\n"
            + "The previous output omitted supporting claims or evidence IDs. "
            + "Return the complete answer JSON again. Every factual claim needs "
            + "at least one CURRENT supporting evidence ID. Use S# document IDs "
            + "when the documents support the answer; use P# for graph evidence. "
            + "Remove any facts not supported by the supplied evidence. "
            + "Do not attach unrelated sources just to populate citations. "
            + "If the evidence cannot support an answer, return "
            + "{\"answer\": \"this is irrelevant\", \"claims\": []}.\n"
            + doc_rule
            + f"Available document IDs: {', '.join(sources_by_id) or 'none'}\n"
            + f"Available evidence IDs: {', '.join(all_ids)}\n"
            + "Previous output (data to correct):\n"
            + json.dumps(previous_output.model_dump(), ensure_ascii=False)
        )

    def answer(self, query: RetrievalQuery, on_progress=None) -> AnswerResponse:
        """Answer a query, using cached results when available and tracking latency."""
        start_ts = perf_counter()
        emit_stage = on_progress or (lambda stage: None)

        if self.cache is not None:
            cache_key = self._build_cache_key(query)
            response, cache_hit = self.cache.get_or_compute(
                cache_key,
                lambda: self._answer(query, emit_stage),
            )
            response.cache_hit = cache_hit
            if cache_hit:
                emit_stage("cache")
        else:
            response = self._answer(query, emit_stage)

        response.elapsed_ms = round((perf_counter() - start_ts) * 1000, 1)
        return response

    def _answer(self, query: RetrievalQuery, progress) -> AnswerResponse:
        """Execute retrieval, LLM generation, citation repair, and response assembly."""
        logger.info("Starting answering pipeline for query: %s", query.question)

        progress("retrieval")
        retrieval_out = self.retriever.retrieve(query)

        prompt_context, sources_by_id, paths_by_id = ContextBuilder.build(retrieval_out)
        user_prompt = PromptBuilder.build(
            query.question,
            prompt_context,
            chat_history=query.chat_history,
        )
        system_prompt = PromptBuilder.SYSTEM_PROMPT

        progress("generation")
        draft_answer = self._generate(user_prompt, system_prompt)
        self._validate_evidence_ids(draft_answer, sources_by_id, paths_by_id)

        needs_repair = self._missing_citations(draft_answer) or self._missing_document_citations(
            draft_answer,
            sources_by_id,
        )
        if needs_repair:
            if not sources_by_id and not paths_by_id:
                draft_answer = GeneratedAnswer(answer="this is irrelevant", claims=[])
            else:
                logger.warning("Answer omitted supporting citations or document evidence; retrying once.")
                repair_prompt = self._build_repair_prompt(
                    user_prompt,
                    draft_answer,
                    sources_by_id,
                    paths_by_id,
                )
                draft_answer = self._generate(repair_prompt, system_prompt)
                self._validate_evidence_ids(draft_answer, sources_by_id, paths_by_id)
                if self._missing_citations(draft_answer):
                    raise ValueError(
                        "The model returned a factual answer without supporting citations after retry. "
                        "Please try the question again."
                    )
                if self._missing_document_citations(draft_answer, sources_by_id):
                    raise ValueError(
                        "The model cited graph paths but omitted the supporting document evidence after retry. "
                        "Please try the question again."
                    )

        progress("validation")
        checked_claims: list[Claim] = []
        used_sources: dict[str, EvidenceSource] = {}
        used_paths: dict[str, EvidencePath] = {}

        for claim in draft_answer.claims:
            for evidence_id in claim.evidence_ids:
                if evidence_id in sources_by_id:
                    used_sources[evidence_id] = sources_by_id[evidence_id]
                elif evidence_id in paths_by_id:
                    path_entry = paths_by_id[evidence_id]
                    used_paths[evidence_id] = path_entry
                    for linked_source_id in path_entry.source_ids:
                        used_sources[linked_source_id] = sources_by_id[linked_source_id]
                else:
                    logger.warning("LLM hallucinated evidence ID: %s. Rejecting claim.", evidence_id)
                    raise ValueError(f"Hallucinated evidence ID referenced by LLM: {evidence_id}")

            checked_claims.append(claim)

        trace_obj = getattr(retrieval_out, "trace", None)
        trace_payload = (
            trace_obj.model_dump()
            if hasattr(type(trace_obj), "model_dump")
            else {}
        )

        return AnswerResponse(
            query=query.question,
            answer=draft_answer.answer,
            claims=checked_claims,
            sources=list(used_sources.values()),
            evidence_paths=list(used_paths.values()),
            subgraph=retrieval_out.subgraph,
            retrieval_trace=trace_payload,
        )

    def _generate(self, prompt: str, system_prompt: str) -> GeneratedAnswer:
        """Invoke the LLM for JSON output and validate against GeneratedAnswer."""
        try:
            raw_payload = self.llm_client.generate_json(prompt, system_prompt)
        except Exception as exc:
            logger.error("LLM generation failed: %s", exc)
            raise RuntimeError(f"LLM generation failed: {exc}") from exc
        try:
            return GeneratedAnswer.model_validate(raw_payload)
        except ValidationError as exc:
            raise ValueError(f"LLM returned invalid schema: {exc}") from exc

    @staticmethod
    def _validate_evidence_ids(answer: GeneratedAnswer, sources: dict, paths: dict) -> None:
        """Ensure every referenced evidence ID exists in the retrieved evidence maps."""
        for claim in answer.claims:
            for evidence_id in claim.evidence_ids:
                if evidence_id not in sources and evidence_id not in paths:
                    raise ValueError(f"Hallucinated evidence ID referenced by LLM: {evidence_id}")

    @staticmethod
    def _missing_citations(answer: GeneratedAnswer) -> bool:
        """Return True when a non-abstention answer lacks populated claims or IDs."""
        if _ABSTENTION_PATTERN.fullmatch(answer.answer.strip()) and not answer.claims:
            return False
        return not answer.claims or any(
            not claim.text.strip() or not claim.evidence_ids for claim in answer.claims
        )

    @staticmethod
    def _missing_document_citations(answer: GeneratedAnswer, sources: dict) -> bool:
        """Require at least one S# document citation per claim when chunks exist."""
        return bool(sources) and any(
            not any(evidence_id in sources for evidence_id in claim.evidence_ids)
            for claim in answer.claims
        )
