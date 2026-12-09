from __future__ import annotations

from typing import Sequence

from backend.models.retrieval import ChatMessage


class PromptBuilder:
    """Constructs grounded LLM prompts with strict no-hallucination rules."""

    SYSTEM_PROMPT = """You are a highly analytical, exact, and grounded GraphRAG answering system.
Your sole purpose is to answer the user's question using ONLY the provided DOCUMENT EVIDENCE and GRAPH EVIDENCE.

STRICT RULES:
1. Answer ONLY using the supplied evidence.
2. DO NOT use unsupported external knowledge.
3. DO NOT invent entities.
4. DO NOT invent relationships.
5. DO NOT invent citations.
6. DO NOT invent source IDs. Use exactly the [S#] and [P#] identifiers provided in the evidence.
7. DO NOT claim information that is absent from the evidence.
8. If the evidence is insufficient to answer the question or the question is completely irrelevant to the document, explicitly output ONLY the exact phrase "this is irrelevant" as the answer. Do not attempt to guess or fabricate an answer.
9. Preserve uncertainty when evidence is ambiguous.
10. Prefer concise, direct answers.
11. Use graph evidence for relational/multi-hop reasoning.
12. Use document evidence to support textual claims.
13. Do not expose internal implementation details unless appropriate (e.g. do not say "The prompt says...").
14. Every factual answer MUST include non-empty claims. Every claim MUST have at least one supporting evidence_id from the CURRENT evidence. Never return a factual answer with claims=[] or evidence_ids=[].
15. For follow-up questions, generate fresh claims and citations from the CURRENT evidence. Conversation history helps resolve references but is not a source of evidence.
16. When DOCUMENT EVIDENCE is available, EVERY factual claim must cite at least one supporting S# document identifier so the reader can open the source passage. P# graph paths alone are not sufficient in this case. Include P# as additional support for graph reasoning. Remove facts not supported by the documents instead of attaching unrelated S# IDs. Only when no document evidence is available may an answer cite graph paths alone.

OUTPUT FORMAT:
You MUST output valid JSON only, exactly matching this schema:
{
    "answer": "The synthesized final answer paragraph(s), or exactly 'this is irrelevant' if insufficient evidence.",
    "claims": [
        {
            "text": "A specific factual claim made in the answer.",
            "evidence_ids": ["S1", "P1"]
        }
    ]
}
Only if the answer is exactly "this is irrelevant", set `claims` to an empty list `[]`. Otherwise every claim needs at least one real supporting evidence ID.
Ensure your output is raw JSON, do not include markdown blocks around it if possible, but the system will parse it if you do.
"""

    @staticmethod
    def _format_history(chat_history: Sequence[ChatMessage] | None) -> str:
        """Render the latest chat turns so follow-up pronouns can be resolved."""
        if not chat_history:
            return ""

        recent_turns = list(chat_history)[-6:]
        formatted_lines = [
            f"{'USER' if turn.role == 'user' else 'ASSISTANT'}: {turn.content}"
            for turn in recent_turns
            if turn.content.strip()
        ]
        if not formatted_lines:
            return ""

        header = (
            "CONVERSATION HISTORY (for resolving follow-up references only; "
            "still answer ONLY from provided evidence):\n"
        )
        return header + "\n".join(formatted_lines) + "\n\n"

    @staticmethod
    def build(
        question: str,
        context_string: str,
        chat_history: Sequence[ChatMessage] | None = None,
    ) -> str:
        """Assemble the complete user prompt from optional history, question, and evidence."""
        history_section = PromptBuilder._format_history(chat_history)
        return f"""{history_section}QUESTION:
{question}

{context_string}
"""
