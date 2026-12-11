"""Citation requirements without network calls or database mutations."""
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock

from backend.config import Settings
from backend.generation.query_service import QueryService
from backend.models.retrieval import GraphPath, RetrievalChunk, RetrievalQuery, Subgraph
from backend.models.triplet import Entity


class TestAnswerCitations(unittest.TestCase):
    def setUp(self):
        self.retriever = MagicMock()
        self.retriever.retrieve.return_value = SimpleNamespace(
            chunks=[
                RetrievalChunk(chunk_id="difficulty_chunk", document_id="rulebook", text="The final round has increased difficulty.",
                    metadata={"filename": "Rulebook.pdf", "page_start": 2, "page_end": 2}),
                RetrievalChunk(chunk_id="unrelated_chunk", document_id="other", text="Each team receives a computer."),
            ], paths=[], subgraph=Subgraph(),
        )
        self.llm = MagicMock()
        self.service = QueryService(Settings(), self.retriever, self.llm)
        self.query = RetrievalQuery(question="What will be the difficulty?")
        self.cited = {"answer": "The final round has increased difficulty.", "claims": [
            {"text": "The final round has increased difficulty.", "evidence_ids": ["S1"]},
        ]}

    def test_missing_claims_are_retried_and_receive_pdf_citation(self):
        self.llm.generate_json.side_effect = [{"answer": self.cited["answer"], "claims": []}, self.cited]
        result = self.service.answer(self.query)
        self.assertEqual(self.llm.generate_json.call_count, 2)
        self.retriever.retrieve.assert_called_once()
        self.assertEqual(result.claims[0].evidence_ids, ["S1"])
        self.assertEqual([source.chunk_id for source in result.sources], ["difficulty_chunk"])
        self.assertEqual(result.sources[0].page_start, 2)
        prompt = self.llm.generate_json.call_args.args[0]
        self.assertIn("CITATION CORRECTION REQUIRED", prompt)
        self.assertIn("Available evidence IDs: S1, S2", prompt)

    def test_claim_without_ids_is_retried(self):
        self.llm.generate_json.side_effect = [{"answer": self.cited["answer"], "claims": [
            {"text": self.cited["answer"], "evidence_ids": []},
        ]}, self.cited]
        self.assertEqual(self.service.answer(self.query).claims[0].evidence_ids, ["S1"])

    def test_valid_citations_need_no_retry_and_exclude_unrelated_sources(self):
        self.llm.generate_json.return_value = self.cited
        result = self.service.answer(self.query)
        self.llm.generate_json.assert_called_once()
        self.assertEqual([source.source_id for source in result.sources], ["S1"])

    def test_repeated_missing_citations_are_not_displayed_as_factual_answer(self):
        self.llm.generate_json.return_value = {"answer": self.cited["answer"], "claims": []}
        with self.assertRaisesRegex(ValueError, "without supporting citations after retry"):
            self.service.answer(self.query)
        self.assertEqual(self.llm.generate_json.call_count, 2)

    def test_fabricated_ids_still_rejected(self):
        self.llm.generate_json.return_value = {"answer": "Unsupported fact.", "claims": [
            {"text": "Unsupported fact.", "evidence_ids": ["S999"]},
        ]}
        with self.assertRaisesRegex(ValueError, "Hallucinated evidence ID"):
            self.service.answer(self.query)
        self.llm.generate_json.assert_called_once()

    def test_fabricated_ids_in_retry_are_rejected(self):
        self.llm.generate_json.side_effect = [{"answer": self.cited["answer"], "claims": []},
            {"answer": "Unsupported fact.", "claims": [{"text": "Unsupported fact.", "evidence_ids": ["S999"]}]}]
        with self.assertRaisesRegex(ValueError, "Hallucinated evidence ID"):
            self.service.answer(self.query)

    def test_abstention_does_not_require_citations(self):
        self.llm.generate_json.return_value = {"answer": "this is irrelevant", "claims": []}
        result = self.service.answer(self.query)
        self.assertEqual(result.sources, [])
        self.llm.generate_json.assert_called_once()

    def test_no_evidence_never_fabricates_sources(self):
        self.retriever.retrieve.return_value.chunks = []
        self.llm.generate_json.return_value = {"answer": "An unsupported factual answer.", "claims": []}
        result = self.service.answer(self.query)
        self.assertEqual(result.answer, "this is irrelevant")
        self.assertEqual(result.sources, [])
        self.llm.generate_json.assert_called_once()

    def test_graph_only_answer_keeps_real_path_citations(self):
        self.retriever.retrieve.return_value.chunks = []
        self.retriever.retrieve.return_value.paths = [GraphPath(
            nodes=[Entity(name="Final Round", type="EVENT"), Entity(name="Increased difficulty", type="CONCEPT")],
            relationships=[{"source": "Final Round", "target": "Increased difficulty", "type": "HAS"}], hops=1,
        )]
        self.llm.generate_json.return_value = {"answer": self.cited["answer"], "claims": [
            {"text": self.cited["answer"], "evidence_ids": ["P1"]},
        ]}
        result = self.service.answer(self.query)
        self.assertEqual(result.evidence_paths[0].path_id, "P1")
        self.llm.generate_json.assert_called_once()

    def _add_graph_path(self):
        self.retriever.retrieve.return_value.paths = [GraphPath(
            nodes=[Entity(name="Final Round", type="EVENT"), Entity(name="Increased difficulty", type="CONCEPT")],
            relationships=[{"source": "Final Round", "target": "Increased difficulty", "type": "HAS"}], hops=1,
        )]

    def test_graph_only_citations_are_retried_when_documents_are_available(self):
        self._add_graph_path()
        self.llm.generate_json.side_effect = [
            {"answer": self.cited["answer"], "claims": [{"text": self.cited["answer"], "evidence_ids": ["P1"]}]},
            {"answer": self.cited["answer"], "claims": [{"text": self.cited["answer"], "evidence_ids": ["S1", "P1"]}]},
        ]
        result = self.service.answer(self.query)
        self.assertEqual(self.llm.generate_json.call_count, 2)
        self.assertEqual(result.claims[0].evidence_ids, ["S1", "P1"])
        self.assertEqual([source.chunk_id for source in result.sources], ["difficulty_chunk"])
        self.assertEqual(result.sources[0].document_name, "Rulebook.pdf")
        self.assertEqual(result.sources[0].page_start, 2)
        self.assertEqual([path.path_id for path in result.evidence_paths], ["P1"])
        self.assertIn("P# graph paths alone do not satisfy", self.llm.generate_json.call_args.args[0])

    def test_repeated_graph_only_answer_cannot_hide_missing_document_evidence(self):
        self._add_graph_path()
        self.llm.generate_json.return_value = {
            "answer": self.cited["answer"], "claims": [{"text": self.cited["answer"], "evidence_ids": ["P1"]}],
        }
        with self.assertRaisesRegex(ValueError, "omitted the supporting document evidence after retry"):
            self.service.answer(self.query)
        self.assertEqual(self.llm.generate_json.call_count, 2)

    def test_each_claim_needs_document_evidence_not_just_one_claim(self):
        self._add_graph_path()
        self.llm.generate_json.side_effect = [
            {"answer": "Difficulty increases, and each team receives a computer.", "claims": [
                {"text": self.cited["answer"], "evidence_ids": ["S1"]},
                {"text": "Each team receives a computer.", "evidence_ids": ["P1"]},
            ]},
            {"answer": "Difficulty increases, and each team receives a computer.", "claims": [
                {"text": self.cited["answer"], "evidence_ids": ["S1"]},
                {"text": "Each team receives a computer.", "evidence_ids": ["S2"]},
            ]},
        ]
        result = self.service.answer(self.query)
        self.assertEqual({source.source_id for source in result.sources}, {"S1", "S2"})
        self.assertEqual(self.llm.generate_json.call_count, 2)

    def test_document_repair_can_abstain_instead_of_inventing_document_support(self):
        self._add_graph_path()
        self.llm.generate_json.side_effect = [
            {"answer": self.cited["answer"], "claims": [{"text": self.cited["answer"], "evidence_ids": ["P1"]}]},
            {"answer": "this is irrelevant", "claims": []},
        ]
        result = self.service.answer(self.query)
        self.assertEqual(result.answer, "this is irrelevant")
        self.assertEqual(result.sources, [])
