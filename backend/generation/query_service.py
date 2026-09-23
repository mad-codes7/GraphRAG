from __future__ import annotations

from typing import Any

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

    def __init__(self, settings: Settings, retriever: HybridRetriever, llm_client: LLMClient):
        self.settings = settings
        self.retriever = retriever
        self.llm_client = llm_client

    def answer(self, query: RetrievalQuery) -> AnswerResponse:
        logger.info("Starting answering pipeline for query: %s", query.question)

        # 1. Retrieve evidence
        retrieval_result = self.retriever.retrieve(query)

        # 2. Build context and map authoritative evidence
        context_string, source_map, path_map = ContextBuilder.build(retrieval_result)

        # 3. Build prompt
        user_prompt = PromptBuilder.build(query.question, context_string)
        system_prompt = PromptBuilder.SYSTEM_PROMPT

        # 4. Generate structured output from LLM
        try:
            raw_json = self.llm_client.generate_json(user_prompt, system_prompt)
        except Exception as e:
            logger.error("LLM generation failed: %s", e)
            raise RuntimeError(f"LLM generation failed: {e}")

        # 5. Validate the structured output against GeneratedAnswer schema
        try:
            generated_answer = GeneratedAnswer.model_validate(raw_json)
        except ValidationError as e:
            logger.error("LLM returned invalid JSON schema: %s", e)
            raise ValueError(f"LLM returned invalid schema: {e}")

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
            subgraph=retrieval_result.subgraph
        )
