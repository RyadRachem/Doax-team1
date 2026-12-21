import json
import tempfile
import unittest
from pathlib import Path

import pymupdf

from app.extraction.pipeline import audit, parse
from app.extraction.pdf_loader import read_pdf


def pdf(*pages):
    with pymupdf.open() as document:
        for text in pages:
            page = document.new_page()
            if text:
                page.insert_text((40, 50), text)
        return document.tobytes()


class PipelineTests(unittest.TestCase):
    def test_source_and_sections(self):
        doc = parse(pdf("Private Name\nCompétences\nPython   SQL", "Languages: French"))
        self.assertIn("Private Name", doc.raw_pages[0])
        self.assertNotIn("Private Name", repr(doc))
        self.assertEqual([(s.page, s.kind, s.text) for s in doc.sections],
                         [(1, "unclassified", "Private Name"), (1, "skills", "Python SQL"),
                          (2, "languages", "French")])

    def test_blank_page(self):
        self.assertEqual(parse(pdf("Skills: Python", "")).blank_pages, [2])

    def test_batch_isolation_and_privacy(self):
        with tempfile.TemporaryDirectory() as folder:
            good = Path(folder, "secret.pdf")
            good.write_bytes(pdf("Private Name\nSkills: SQL"))
            bad = Path(folder, "bad.pdf")
            bad.write_bytes(b"invalid")
            report = audit([bad, good, good])
            self.assertEqual(report["counts"]["failed"], 1)
            self.assertEqual(report["counts"]["duplicates"], 1)
            self.assertEqual(report["counts"]["unique_parsed"], 1)
            self.assertNotIn("Private Name", json.dumps(report))
            self.assertNotIn("secret", json.dumps(report))

    def test_type_and_size(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError, "invalid_extension"):
                read_pdf(Path(folder, "file.txt"))
            path = Path(folder, "large.pdf")
            with path.open("wb") as handle:
                handle.truncate(11 * 1024 * 1024)
            with self.assertRaisesRegex(ValueError, "too_large"):
                read_pdf(path)
