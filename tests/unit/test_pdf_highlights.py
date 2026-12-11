"""Offline checks for citation annotations on original PDF pages."""
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

import pymupdf

from backend.generation.pdf_highlights import highlight_pdf, select_citation_passage


class TestPdfHighlights(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "original.pdf"
        with pymupdf.open() as pdf:
            first = pdf.new_page()
            first.insert_text((72, 72), "This introduction must stay unhighlighted.")
            second = pdf.new_page()
            second.insert_text((72, 72), "Teams can have at most three members.")
            second.insert_text((72, 92), "Each team receives a single computer.")
            second.insert_text((72, 132), "Other unrelated rules must stay unhighlighted.")
            third = pdf.new_page()
            third.insert_text((72, 72), "Rounds of Competition:")
            third.insert_text((72, 92), "The contest will have two rounds:")
            third.insert_text((72, 112), "o Preliminary Round (Online Round)")
            third.insert_text((72, 132), "o Final Round (Only for qualified teams, and will be held offline)")
            third.insert_text((72, 172), "Contest Hall Regulations: No personal items are allowed.")
            pdf.save(self.path)

    def test_wrapped_passage_preserves_pdf_and_original(self):
        original = self.path.read_bytes()
        data, count, first, _ = highlight_pdf(
            self.path, "Teams can have at most three members.\nEach team receives a single computer.", 2, 2,
        )
        self.assertEqual(first, 2)
        self.assertGreater(count, 10)
        self.assertEqual(self.path.read_bytes(), original)
        with pymupdf.open(stream=data, filetype="pdf") as result, pymupdf.open(self.path) as source:
            self.assertEqual(len(result), len(source))
            self.assertEqual(result[1].get_text(), source[1].get_text())
            self.assertEqual(result[1].rect, source[1].rect)
            self.assertEqual(list(result[0].annots() or []), [])
            page = result[1]
            marks = page.get_drawings()
            self.assertGreater(len(marks), 10)
            self.assertLess(max(mark["rect"].y1 for mark in marks), 110)
            self.assertEqual(list(page.annots() or []), [])

    def test_old_page_hint_is_corrected(self):
        _, count, page, _ = highlight_pdf(self.path, "Each team receives a single computer.", 1, 1)
        self.assertGreater(count, 0)
        self.assertEqual(page, 2)

    def test_unmatched_text_does_not_invent_highlights(self):
        data, count, _, _ = highlight_pdf(self.path, "There are no matching words here whatsoever.", 1, 1)
        self.assertEqual(count, 0)
        with pymupdf.open(stream=data, filetype="pdf") as result:
            self.assertTrue(all(not list(page.annots() or []) for page in result))
            self.assertTrue(all(not page.get_drawings() for page in result))

    def test_each_citation_gets_its_own_highlights(self):
        first, _, _, _ = highlight_pdf(self.path, "Teams can have at most three members.", 2, 2)
        second, _, _, _ = highlight_pdf(self.path, "Each team receives a single computer.", 2, 2)
        with pymupdf.open(stream=first, filetype="pdf") as one, pymupdf.open(stream=second, filetype="pdf") as two:
            page_one, page_two = one[1], two[1]
            self.assertLess(max(mark["rect"].y1 for mark in page_one.get_drawings()), min(mark["rect"].y0 for mark in page_two.get_drawings()))

    def test_empty_evidence_does_not_highlight(self):
        _, count, _, _ = highlight_pdf(self.path, "", 2, 2)
        self.assertEqual(count, 0)

    def test_highlight_endpoint_uses_stored_chunk_and_exposes_navigation(self):
        from backend.api.routes import documents
        from backend.config import Settings

        with patch.object(documents, "_find_uploaded_file", return_value=self.path), \
             patch.object(documents, "Neo4jClient") as client_cls, \
             patch.object(documents, "Neo4jRepository") as repo_cls:
            repo_cls.return_value.get_document_chunks.return_value = [{
                "id": "chunk_a", "text": "Each team receives a single computer.",
                "page_start": 1, "page_end": 1,
            }]
            response = documents.get_highlighted_document("doc_a", "chunk_a", Settings())
            self.assertEqual(response.media_type, "application/pdf")
            self.assertEqual(response.headers["x-highlight-page"], "2")
            self.assertGreater(int(response.headers["x-highlight-matches"]), 0)
            self.assertIn("X-Highlight-Page", response.headers["access-control-expose-headers"])
            self.assertGreater(float(response.headers["x-highlight-top"]), 0)
            self.assertEqual(response.headers["cache-control"], "no-store")
            client_cls.return_value.close.assert_called_once()
            with pymupdf.open(stream=response.body, filetype="pdf") as pdf:
                self.assertGreater(len(pdf[1].get_drawings()), 0)

    def test_highlight_endpoint_rejects_chunk_from_another_document(self):
        from backend.api.routes import documents
        from backend.config import Settings
        from fastapi import HTTPException

        with patch.object(documents, "_find_uploaded_file", return_value=self.path), \
             patch.object(documents, "Neo4jClient"), \
             patch.object(documents, "Neo4jRepository") as repo_cls:
            repo_cls.return_value.get_document_chunks.return_value = []
            with self.assertRaises(HTTPException) as error:
                documents.get_highlighted_document("doc_a", "chunk_elsewhere", Settings())
            self.assertEqual(error.exception.status_code, 404)

    def test_saved_citation_recovers_after_chunk_ids_change(self):
        from backend.api.routes import documents
        from backend.config import Settings

        with patch.object(documents, "_find_uploaded_file", return_value=self.path), \
             patch.object(documents, "Neo4jClient"), \
             patch.object(documents, "Neo4jRepository") as repo_cls:
            repo_cls.return_value.get_document_chunks.return_value = []
            citation = documents.CitationHighlightRequest(
                chunk_id="old_chunk_id", text="Each team receives a single computer.", page_start=2,
            )
            response = documents.highlight_saved_citation("doc_a", citation, Settings())
            self.assertEqual(response.status_code, 200)
            self.assertGreater(int(response.headers["x-highlight-matches"]), 0)
            self.assertEqual(response.headers["x-highlight-page"], "2")

    def test_difficulty_question_selects_only_supporting_sentence(self):
        expected = "The final round will consist of 8 problems with increased difficulty."
        chunk = (
            "Teams will be ranked based on their performance in the preliminary round. "
            "The preliminary round has 8 problems with varying levels of difficulty. "
            + expected + " Each team will have access to only one PC during the final round."
        )
        passage = select_citation_passage(
            chunk, "what will be difficulty",
            "The Final Round features problems of increased difficulty compared to the Preliminary Round.",
        )
        self.assertEqual(passage, expected)

    def test_question_focus_excludes_neighboring_rules_from_pdf(self):
        chunk = "Teams can have at most three members. Each team receives a single computer."
        passage = select_citation_passage(chunk, "How many computers does a team get?", "Each team receives one computer.")
        self.assertEqual(passage, "Each team receives a single computer.")
        data, _, _, _ = highlight_pdf(self.path, passage, 2, 2)
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            page = pdf[1]
            marks = page.get_drawings()
            self.assertGreater(min(mark["rect"].y0 for mark in marks), 75)
            self.assertLess(max(mark["rect"].y1 for mark in marks), 110)

    def test_unrelated_focus_does_not_fall_back_to_entire_chunk(self):
        self.assertEqual(select_citation_passage("Teams receive a single computer.", "What is the entry fee?", "Registration costs ten dollars."), "")

    def test_difficulty_highlight_excludes_attached_pdf_headings(self):
        statement = "The final round will consist of 8 problems with increased difficulty."
        self.assertEqual(select_citation_passage(
            "Final Round Rules (Offline): 1.Problem Set: " + statement + " Each team gets one PC.",
            "what will be difficulty", "Final round problems have increased difficulty.",
        ), statement)

    def test_online_offline_bullets_select_actual_round_descriptions(self):
        text = (
            "2.Rounds of Competition: The contest will have two rounds: "
            "o Preliminary Round (Online Round) "
            "o Final Round (Only for qualified teams, and will be held offline) "
            "3.Contest Hall Regulations: No personal items are allowed."
        )
        passage = select_citation_passage(text, "is wcpc online or offline", "The preliminary round is online and the final round is offline.")
        self.assertIn("Preliminary Round (Online Round)", passage)
        self.assertIn("held offline", passage)
        self.assertNotIn("personal items", passage)
        data, count, page_number, top = highlight_pdf(self.path, passage, 3, 3)
        self.assertGreater(count, 10)
        self.assertEqual(page_number, 3)
        self.assertGreater(top, 0)
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            # Marks remain visible even with annotation rendering turned off.
            page = pdf[2]
            original = pymupdf.open(self.path)
            self.assertNotEqual(page.get_pixmap(annots=False).samples, original[2].get_pixmap(annots=False).samples)
            original.close()
            self.assertLess(max(mark["rect"].y1 for mark in page.get_drawings()), 150)

    def test_heading_only_citation_recovers_bullets_from_original_page(self):
        from backend.api.routes import documents
        from backend.config import Settings

        self.assertEqual(select_citation_passage("Preliminary Round Rules (Online): 1.", "is wcpc online or offline", "The preliminary round is online."), "")
        with patch.object(documents, "_find_uploaded_file", return_value=self.path), \
             patch.object(documents, "Neo4jClient"), \
             patch.object(documents, "Neo4jRepository") as repo_cls:
            repo_cls.return_value.get_document_chunks.return_value = [{
                "id": "heading_chunk", "text": "Preliminary Round Rules (Online): 1.", "page_start": 3, "page_end": 3,
            }]
            response = documents.highlight_saved_citation("doc_a", documents.CitationHighlightRequest(
                chunk_id="heading_chunk", question="is wcpc online or offline",
                claim="The preliminary round is online and the final round is offline.",
            ), Settings())
            self.assertEqual(response.status_code, 200)
            self.assertGreater(int(response.headers["x-highlight-matches"]), 10)
            self.assertEqual(response.headers["x-highlight-page"], "3")

    def test_partial_chunk_does_not_outrank_complete_round_descriptions(self):
        from backend.api.routes import documents
        from backend.config import Settings

        with patch.object(documents, "_find_uploaded_file", return_value=self.path), \
             patch.object(documents, "Neo4jClient"), \
             patch.object(documents, "Neo4jRepository") as repo_cls:
            repo_cls.return_value.get_document_chunks.return_value = [{
                "id": "partial_chunk", "text": "Teams from the preliminary round qualify for the offline final round.",
                "page_start": 3, "page_end": 3,
            }]
            response = documents.highlight_saved_citation("doc_a", documents.CitationHighlightRequest(
                chunk_id="partial_chunk", question="is wcpc online or offline",
                claim="The preliminary round is online and the final round is offline.",
            ), Settings())
            self.assertGreater(int(response.headers["x-highlight-matches"]), 10)
            with pymupdf.open(stream=response.body, filetype="pdf") as pdf:
                marks = pdf[2].get_drawings()
                self.assertLess(min(mark["rect"].y0 for mark in marks), 112)
                self.assertGreater(max(mark["rect"].y1 for mark in marks), 132)
