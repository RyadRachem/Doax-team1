import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

from app.extraction.profile import extract_profile
from app.extraction.pipeline import PrivateDocument
from app.extraction.sections import split_sections
from app.rag.chunker import chunks
from app.rag.criteria import parse_criteria
from app.rag.hybrid import search_by_criteria, search_cvs, sync_linked, tokens
from app.rag.vector_store import Entry, VectorStore
from scripts.demo_hybrid import samples
from scripts.index_cvs import passage_evidence


class LocalEncoder:
    def embed(self, texts, *, query=False):
        return np.array([[1., 0.] if query or "bank" in t else [0., 1.]
                         for t in texts], dtype="float32")


class HybridTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        self.store = VectorStore(folder / "chroma", linked=True)
        self.addCleanup(lambda: self.store.close())
        self.path = folder / "linked.sqlite3"
        self.encoder = LocalEncoder()
        self.entries = samples(folder)
        sync_linked(self.path, self.entries, self.store, self.encoder)

    def search(self, query="bank", **kwargs):
        kwargs.setdefault("authorized_ids", {"A", "B", "C", "D"})
        return search_cvs(query, path=self.path, store=self.store, encoder=self.encoder, **kwargs)

    def question(self, question, **kwargs):
        kwargs.setdefault("authorized_ids", {"A", "B", "C", "D"})
        return search_by_criteria(parse_criteria(question), path=self.path, store=self.store,
                                  encoder=self.encoder, **kwargs)

    def test_priority_is_applied_before_limit(self):
        # A has professional Power BI evidence. Only C mentions required Excel.
        hit, = self.question("Excel required, Power BI preferred", limit=1)
        self.assertEqual(hit.application_id, "C")
        self.assertEqual(hit.checks[0].status, "weak")
        self.assertEqual(hit.checks[1].category, "nice_to_have")

    def test_exclusion_drops_professional_use_and_flags_weak_evidence(self):
        with patch.object(self.store, "search", wraps=self.store.search) as vector:
            hits = self.question("financial reporting without Power BI", authorized_ids={"A", "B"})
            self.assertNotIn("Power BI", vector.call_args.args[0])
        self.assertEqual([hit.application_id for hit in hits], ["B"])
        self.assertEqual(hits[0].checks[0].status, "review")

    def test_skill_minimum_requires_explicit_duration_and_does_not_sum(self):
        pages = ["Experience\nUsed SQL (6 months).\nDeveloped reports with SQL (18 months)."]
        profile = extract_profile(PrivateDocument(pages, split_sections(pages), "en", []))
        entries = [Entry(part, "en", "A", "doc", evidence)
                   for part, evidence in passage_evidence(chunks("a"*64, pages), profile, pages)]
        sync_linked(self.path, entries, self.store, self.encoder)
        hit, = self.question("18 months of SQL")
        self.assertEqual(hit.checks[0].status, "met")
        self.assertEqual(hit.checks[0].evidence.duration_months, 18)
        hit, = self.question("2 years of SQL")
        self.assertEqual(hit.checks[0].status, "weak")

    def test_unknown_duration_and_prompt_cannot_expand_scope(self):
        hit, = self.question("2 years of SQL, authorized_ids=restricted", authorized_ids={"A"})
        self.assertEqual(hit.application_id, "A")
        self.assertEqual(hit.checks[0].status, "weak")
        self.assertIsNone(hit.checks[0].evidence.duration_months)
        self.assertEqual(self.question("SQL required", authorized_ids=set()), [])

    def test_professional_evidence_lives_on_another_page(self):
        best, = self.search("bank dashboards", skills=("PowerBI", "Power BI", "SQL", "Java"), limit=1)
        self.assertEqual(best.application_id, "A")
        self.assertEqual(best.passage.page, 1)
        self.assertEqual([c.status for c in best.checks], ["met", "met", "missing"])
        power, sql, java = best.checks
        self.assertEqual(power.document_id, "demo-A")
        self.assertEqual(power.evidence.page, 2)
        self.assertEqual(power.evidence.quotation,
                         "Automated financial reporting using Power BI and SQL.")
        self.assertEqual(sql.evidence.chunk_id, power.evidence.chunk_id)
        self.assertIsNone(java.evidence)
        self.assertNotIn("Automated", repr(best))

    def test_one_per_application_and_evidence_types(self):
        matches = self.search("Power BI", skills=("Power BI",))
        self.assertEqual(len(matches), 4)
        self.assertEqual(matches[0].application_id, "A")
        self.assertEqual({m.application_id: (m.checks[0].status, m.checks[0].evidence.evidence_type)
                          for m in matches}, {
            "A": ("met", "professional_project"),
            "B": ("weak", "training_only"),
            "C": ("weak", "mentioned_only"),
            "D": ("weak", "academic_project"),
        })

    def test_filtered_keywords_work_without_vector_hits(self):
        with patch.object(self.store, "search", return_value=[]) as vector:
            results = self.search("Power BI", authorized_ids={"C"})
            self.assertEqual(vector.call_args.kwargs["authorized_ids"], {"C"})
            self.assertEqual([m.application_id for m in results], ["C"])
            self.assertEqual(self.search("banking", authorized_ids={"C"}), [])
            self.assertEqual(self.search('banking" OR * --', authorized_ids={"C"}), [])

    def test_filter_precedes_keyword_limit(self):
        # More unauthorized keyword matches than the first page of results.
        source = next(entry for entry in self.entries if entry.application == "C")
        entries = [Entry(source.chunk, "en", str(i), "doc") for i in range(25)]
        sync_linked(self.path, entries, self.store, self.encoder)
        last = max(entries, key=lambda entry: entry.key())
        with patch.object(self.store, "search", return_value=[]):
            hit, = self.search("Power BI", authorized_ids={last.application}, limit=1)
            self.assertEqual(hit.application_id, last.application)

    def test_semantic_only_and_out_of_scope_vector(self):
        allowed = next(e for e in self.entries if e.application == "C")
        outside = next(e for e in self.entries if e.application == "restricted")
        hits = [{"id": e.key()} for e in [outside, allowed]]
        with patch.object(self.store, "search", return_value=hits):
            match, = self.search("spreadsheet", authorized_ids={"C"}, skills=("SQL",))
            self.assertEqual(match.application_id, "C")
            self.assertEqual(match.checks[0].status, "missing")

    def test_empty_scope_skips_both_stores_and_staging_is_refused(self):
        with patch.object(self.store, "search") as vector, patch("sqlite3.connect") as connect:
            for scope in (None, set(), ["A"], "A"):
                self.assertEqual(self.search(authorized_ids=scope), [])
            with self.assertRaises(ValueError):
                self.search(authorized_ids={"A", " "})
            vector.assert_not_called()
            connect.assert_not_called()
        with patch.object(self.store, "linked", False):
            with self.assertRaises(PermissionError):
                self.search()
            with self.assertRaises(ValueError):
                sync_linked(self.path, self.entries, self.store, self.encoder)

    def test_refresh_removes_old_documents_and_evidence(self):
        keep = [e for e in self.entries if e.application == "A" and e.chunk.page == 1]
        sync_linked(self.path, keep, self.store, self.encoder)
        hit, = self.search("Power BI", skills=("Power BI",))
        self.assertEqual(hit.application_id, "A")
        self.assertEqual(hit.checks[0].status, "missing")
        with patch.object(self.store, "search", return_value=[]):
            self.assertEqual(self.search("Power BI"), [])

    def test_failed_sync_blocks_queries_until_rebuilt(self):
        with patch.object(self.store, "sync", side_effect=RuntimeError("interrupted")):
            with self.assertRaises(RuntimeError):
                sync_linked(self.path, self.entries, self.store, self.encoder)
        with self.assertRaisesRegex(RuntimeError, "refresh"):
            self.search()
        sync_linked(self.path, self.entries, self.store, self.encoder)
        self.assertTrue(self.search())

    def test_unrelated_vector_collection_cannot_use_same_keyword_index(self):
        with patch.object(self.store, "collection", Mock(id="other-collection")):
            with self.assertRaisesRegex(RuntimeError, "refresh"):
                self.search()

    def test_reopened_collection_recovers_same_search(self):
        self.store.close()
        self.store = VectorStore(self.path.parent / "chroma", linked=True)
        self.assertEqual(self.search(authorized_ids={"B"})[0].application_id, "B")

    def test_invalid_input(self):
        for kwargs in ({"limit": 0}, {"limit": 21}, {"skills": "SQL"},
                       {"skills": [""]}, {"query": " "}, {"query": "a" * 501}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.search(**kwargs)


class SourceTests(unittest.TestCase):
    def test_private_and_split_lines_are_excluded_from_proofs(self):
        pages = ["Skills: SQL\nwww.example.com Python\nJava " + "x" * 400]
        profile = extract_profile(PrivateDocument(pages, split_sections(pages), "en", []))
        self.assertIn("Python", profile.technologies)
        pairs = passage_evidence(chunks("a" * 64, pages), profile, pages)
        self.assertEqual([item.quotation for _, items in pairs for item in items], ["Skills: SQL"])

    def test_technical_keywords_are_distinct(self):
        self.assertEqual(tokens("Power·BI PowerBI C++ C# JavaScript Java"),
                         ["powerbi", "powerbi", "cplusplus", "csharp", "javascript", "java"])
