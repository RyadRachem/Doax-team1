from contextlib import closing
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from app.mock_backend.documents import active_index, replace_cv
from app.mock_backend.history import Backend
from app.mock_backend.seed import seed
from app.mock_backend.tools import ReviewTools
from app.rag.hybrid import search_cvs
from app.rag.vector_store import VectorStore
from tests.ingestion.test_intake import Encoder, pdf


class VersionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.backend = Backend(temp.name)
        self.key = seed(self.backend)
        self.tools = ReviewTools(self.backend, authorized_recruitments={self.key})
        self.history = self.tools.get_version_history

    def test_review_is_version_specific(self):
        first, second = self.history("hiring_request", self.key)
        self.assertEqual(first["events"][0]["note"], "Specify reporting tools")
        self.assertEqual(second["events"], [])
        for entity in ("posting", "search_strategy"):
            self.backend.publish(entity, self.key, "Edited", "hr", expected=1)
            old, new = self.history(entity, self.key)
            self.assertEqual(old["events"][0]["kind"], "approved")
            self.assertEqual(new["events"], [])
            with self.assertRaises(ValueError):
                self.backend.review(entity, self.key, 1, "hr")
        with self.assertRaises(ValueError):
            self.backend.interview(self.key, "I3", "C", "hr")

    def test_mismatch_and_read_only_scope(self):
        report = self.tools.check_consistency(self.key)
        self.assertEqual(report["warnings"], ["older_rubric","rubric_version_mismatch","criteria_mismatch"])
        self.assertEqual(report["flagged_evaluations"], ["I1"])
        self.assertEqual([a["rubric_version"] for a in report["assessments"]], [1,2])
        self.assertTrue(self.history("evaluation","I1")[0]["older_rubric"])
        self.assertFalse(self.history("evaluation","I2")[0]["older_rubric"])
        denied = ReviewTools(self.backend, authorized_recruitments=set())
        with self.assertRaises(LookupError):
            denied.check_consistency(self.key)
        with self.assertRaises(LookupError):
            denied.get_version_history("evaluation", "I1")
        with self.tools._read() as db, self.assertRaises(sqlite3.OperationalError):
            db.execute("DELETE FROM revisions")

    def test_matching_rubrics_and_unscored_change(self):
        b = self.backend
        b.publish("posting", "R2", "Reporting", "hr")
        b.review("posting", "R2", 1, "hr")
        rule = {"SQL":{"weight":100,"scale_max":5}}
        b.publish("rubric", "R2", rule, "hr")
        tools = ReviewTools(b, authorized_recruitments={"R2"})
        for name in ("C","D"):
            b.interview("R2", name, name, "hr")
            b.submit(name, {"SQL":4}, "assessor")
        self.assertEqual(tools.check_consistency("R2")["warnings"], [])
        b.publish("rubric", "R2", rule, "hr", expected=1)
        self.assertEqual(tools.check_consistency("R2")["warnings"], ["older_rubric"])

    def test_frozen_interview_and_amendment(self):
        b = self.backend
        b.interview(self.key, "I3", "C", "hr")
        self.assertEqual([len(r["events"]) for r in self.history("rubric", self.key)], [1,1])
        b.publish("rubric", self.key, {"Excel":{"weight":100,"scale_max":5}}, "hr", expected=2)
        b.publish("posting", self.key, "Changed title", "hr", expected=1)
        b.submit("I3", {"SQL":3,"Reporting":4}, "assessor")
        with self.assertRaises(ValueError):
            b.submit("I3", {"SQL":5,"Reporting":4}, "assessor")
        with self.assertRaises(ValueError):
            b.amend("I3", {"Excel":3}, "assessor", "Wrong grid", 1)
        b.amend("I3", {"SQL":4,"Reporting":4}, "assessor", "Correct transcription", 1)
        original, amended = self.history("evaluation","I3")
        self.assertEqual(original["body"]["scores"]["SQL"], 3)
        self.assertEqual(amended["body"]["amends"], 1)
        self.assertEqual(amended["body"]["rubric_version"], 2)
        self.assertEqual(amended["body"]["posting_version"], 1)
        self.assertEqual(len(self.tools.check_consistency(self.key)["assessments"]), 3)

    def test_decision_reason_and_stale_write(self):
        b = self.backend
        b.decide(self.key, "A", "hold", "hr")
        with self.assertRaises(ValueError):
            b.decide(self.key, "A", "proceed", "hr", 1, "  ")
        b.decide(self.key, "A", "proceed", "hr", 1, "Reference received")
        with self.assertRaises(ValueError):
            b.decide(self.key, "A", "hold", "hr", 1, "Stale edit")
        self.assertEqual([r["body"]["outcome"] for r in self.history("decision","A")], ["hold","proceed"])

    def test_cv_replacement_retry_and_failed_snapshot(self):
        b = self.backend
        def upload(path, expected, encoder=Encoder()):
            return replace_cv(b, self.key, "A", "D", path, "hr", encoder, expected=expected)
        first = pdf(b.root/"first.pdf")
        second = pdf(b.root/"second.pdf", "Experience\nDeveloped financial reporting systems using Java.")
        upload(first, 0)
        old = active_index(b)
        with self.assertRaises(RuntimeError):
            upload(second, 1, Mock(embed=Mock(side_effect=RuntimeError("offline"))))
        self.assertEqual(active_index(b), old)
        self.assertEqual(upload(second, 1), 2)
        self.assertEqual(upload(second, 1), 2)
        self.assertEqual(len(self.history("cv", "D")), 2)
        live = active_index(b)
        self.assertNotEqual(old, live)
        with closing(VectorStore(live/"chroma", linked=True)) as store:
            metadata = store.collection.get(include=["metadatas"])["metadatas"]
            self.assertEqual({m["document_version"] for m in metadata}, {2})
            hits = search_cvs("Java", authorized_ids={"A"}, store=store, encoder=Encoder(),
                              path=live/"linked.sqlite3")
            self.assertIn("Java", hits[0].passage.excerpt)
            self.assertNotIn("Python", hits[0].passage.excerpt)
