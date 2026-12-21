import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf

from app.extraction.batch import ingest
from app.extraction.cache import open_cache
from app.extraction.exports import export_batch
from app.extraction.pdf_loader import read_pdf
from app.schemas.candidate import CandidateImport


def pdf(skill):
    with pymupdf.open() as doc:
        doc.new_page().insert_text((40, 50), f"Demo Name\ndemo@example.org\nSkills: {skill}")
        return doc.tobytes()


class BatchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.db = root / "private/cache.sqlite3"
        self.out = root / "export"
        self.a, self.b = root / "a.pdf", root / "b.pdf"
        self.a.write_bytes(pdf("Python"))
        self.b.write_bytes(pdf("SQL"))
        self.mapping = root / "links.csv"

    def test_dry_run_does_not_create_or_change_cache(self):
        report = ingest([self.a], self.db, dry_run=True)
        self.assertEqual(report["counts"], {"would_extract": 1})
        self.assertFalse(self.db.parent.exists())
        ingest([self.a], self.db)
        before = self.db.read_bytes()
        report = ingest([self.a, self.b], self.db, dry_run=True)
        self.assertEqual(report["counts"], {"cached": 1, "would_extract": 1})
        self.assertEqual(before, self.db.read_bytes())

    def test_rerun_modified_and_versioned_files(self):
        paths = [self.a, self.b]
        ingest(paths, self.db)
        with patch("app.extraction.batch.process", side_effect=AssertionError):
            self.assertEqual(ingest(paths, self.db)["counts"], {"cached": 2})
        self.a.write_bytes(pdf("Docker"))
        self.assertEqual(ingest(paths, self.db)["counts"], {"cached": 1, "extracted": 1})
        with patch("app.extraction.batch.extraction_version", return_value="v2"):
            self.assertEqual(ingest(paths, self.db)["counts"], {"extracted": 2})

    def test_resume_after_interrupt(self):
        def interrupt(current, total):
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            ingest([self.a, self.b], self.db, progress=interrupt)
        with open_cache(self.db, dry_run=True) as db:
            batch_id, finished = db.execute("SELECT id, finished FROM batches").fetchone()
            self.assertIsNone(finished)
        with self.assertRaises(ValueError):
            export_batch(self.db, batch_id, self.out)
        report = ingest([self.a, self.b], self.db)
        self.assertEqual(report["counts"], {"cached": 1, "extracted": 1})

    def test_bad_file_and_duplicates(self):
        self.b.write_bytes(b"%PDF-invalid")
        report = ingest([self.a, self.b, self.a], self.db)
        self.assertEqual(report["counts"], {"duplicate": 1, "failed": 1, "extracted": 1})
        result = export_batch(self.db, report["batch_id"], self.out)
        folder = Path(result["folder"])
        with (folder / "summary.csv").open(newline="") as stream:
            self.assertEqual([row["status"] for row in csv.DictReader(stream)],
                             ["extracted", "failed", "duplicate"])
        draft = json.loads((folder / "profiles.jsonl").read_text(encoding="utf-8"))
        self.assertNotIn("contact", draft["profile"])
        self.assertNotIn("demo@example.org", json.dumps(draft))
        self.assertEqual(draft["profile"]["skills"], ["Python"])
        self.assertFalse((folder / "import.jsonl").exists())
        self.b.write_bytes(pdf("Java"))
        self.assertEqual(ingest([self.a, self.b], self.db)["counts"], {"cached": 1, "extracted": 1})

    def test_one_digest_two_applications(self):
        digest, _ = read_pdf(self.a)
        self.mapping.write_text("document_sha256,application_id,document_id\n"
                                f"{digest},app1,doc1\n{digest},app2,doc2\n")
        report = ingest([self.a], self.db)
        result = export_batch(self.db, report["batch_id"], self.out, self.mapping)
        path = Path(result["folder"]) / "import.jsonl"
        linked = [CandidateImport.model_validate_json(line) for line in path.read_text().splitlines()]
        self.assertEqual([r.application_id for r in linked], ["app1", "app2"])
        self.assertEqual(result["profiles"], 1)

    def test_invalid_mapping_does_not_publish_partial_export(self):
        digest, _ = read_pdf(self.a)
        report = ingest([self.a], self.db)
        for row in (f"{digest},app1,doc1", f"{'0'*64},app2,doc2", "invalid,app2,doc2"):
            self.mapping.write_text("document_sha256,application_id,document_id\n"
                                    f"{digest},app1,doc1\n{row}\n")
            with self.assertRaises(ValueError):
                export_batch(self.db, report["batch_id"], self.out, self.mapping)
            self.assertFalse(list(self.out.glob("*/profiles.jsonl")))

    def test_corrupted_payload_rebuilt(self):
        ingest([self.a], self.db)
        with open_cache(self.db, dry_run=False) as db, db:
            db.execute("UPDATE drafts SET payload = '{}'")
        self.assertEqual(ingest([self.a], self.db)["counts"], {"extracted": 1})
