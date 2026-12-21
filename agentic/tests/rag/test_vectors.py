import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pymupdf

from app.extraction.batch import ingest
from app.extraction.pdf_loader import read_pdf
from app.rag.chunker import Chunk, MAX_CHARS, chunks
from app.rag.embeddings import Encoder
from app.rag.model_files import DIRECTORY, WEIGHTS
from app.rag.vector_store import Entry, VectorStore
from scripts.index_cvs import snapshot


class SimpleEncoder:
    def __init__(self):
        self.calls = 0

    def embed(self, texts, *, query=False):
        self.calls += 1
        return np.array([[1., 0.] if "Python" in t else [0., 1.] for t in texts], dtype="float32")


def entry(text="Python", application="A", document="doc1"):
    return Entry(Chunk("a"*64, 1, "skills", 2, 2, 0, text), "en", application, document)


class ChunkTests(unittest.TestCase):
    def test_pages_and_sensitive_lines(self):
        pages = ["Private Name\nProfile\nPrivate intro\nSkills: Python\nAge: 20\nSQL\n"
                 "Contact\nsecret@example.com", "Formation\nLicence\nTéléphone: 0555666777"]
        result = list(chunks("test", pages))
        self.assertEqual([(c.page, c.section, c.start, c.text) for c in result],
                         [(1, "skills", 4, "Python"), (1, "skills", 6, "SQL"),
                          (2, "education", 2, "Licence")])
        self.assertNotIn("Python", repr(result))

    def test_large_line_split_unique_and_reproducible(self):
        pages = ["Projects\n" + ("X" * MAX_CHARS) * 3]
        result = list(chunks("test", pages))
        self.assertEqual(len({c.key() for c in result}), 3)
        self.assertTrue(all(len(c.text) <= MAX_CHARS for c in result))
        self.assertEqual(result, list(chunks("test", pages)))

    def test_manifest_and_changed_file(self):
        with tempfile.TemporaryDirectory() as root:
            pdf = Path(root) / "test.pdf"
            db = Path(root) / "cache.sqlite3"
            links = Path(root) / "links.csv"
            with pymupdf.open() as doc:
                doc.new_page().insert_text((40, 50), "Skills: Python")
                doc.save(pdf)
            digest, data = read_pdf(pdf)
            ingest([pdf], db)
            links.write_text("document_sha256,application_id,document_id\n"
                             f"{digest},A,1\n{digest},B,2\n")
            entries, _ = snapshot([pdf], db, links)
            self.assertEqual([e.application for e in entries], ["A", "B"])
            pdf.write_bytes(data + b"\n")
            with self.assertRaisesRegex(ValueError, "Unknown PDF"):
                snapshot([pdf], db, links)
            with self.assertRaisesRegex(ValueError, "ingest_cvs"):
                snapshot([pdf], db, None)


class StoreTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.encoder = SimpleEncoder()

    def test_shared_file_isolation_and_persistence(self):
        with closing(VectorStore(self.path, linked=True)) as store:
            result = store.sync([entry(), entry(application="B", document="doc2")], self.encoder)
            self.assertEqual(result["embedded_texts"], 1)
            self.assertEqual(store.collection.get(include=["documents"])["documents"], [None, None])
        with closing(VectorStore(self.path, linked=True)) as store:
            hits = store.search("Python", self.encoder, authorized_ids={"A"})
            self.assertEqual([h["source"]["application_id"] for h in hits], ["A"])
            self.assertEqual(store.search("Python", self.encoder, authorized_ids={"C"}), [])
            self.assertEqual(store.search("Python", None, authorized_ids=set()), [])

    def test_query_filter_sent_to_chroma(self):
        store = VectorStore.__new__(VectorStore)
        store.linked = True
        store.collection = Mock()
        store.collection.query.return_value = {"ids": [[]], "metadatas": [[]], "distances": [[]]}
        store.search("SQL", self.encoder, authorized_ids={"B", "A"})
        self.assertEqual(store.collection.query.call_args.kwargs["where"],
                         {"application_id": {"$in": ["A", "B"]}})

    def test_linking_copies_only_matching_staged_vectors(self):
        with closing(VectorStore(self.path, linked=False)) as stage:
            stage.sync([entry(application="", document="")], self.encoder)
        with closing(VectorStore(self.path, linked=True)) as store:
            result = store.sync([entry(), entry("SQL", "B", "doc2")], self.encoder)
            self.assertEqual(result["from_staging"], 1)
            self.assertEqual(result["embedded_texts"], 1)
            hits = store.search("Python", self.encoder, authorized_ids={"A"})
            self.assertEqual(hits[0]["source"]["document_id"], "doc1")

    def test_rerun_and_replace(self):
        with closing(VectorStore(self.path, linked=True)) as store:
            items = [entry(), entry("Docker", "B", "doc2")]
            store.sync(items, self.encoder)
            self.assertEqual(store.sync(items, None)["reused"], 2)
            result = store.sync([entry("SQL")], self.encoder)
            self.assertEqual((result["removed"], result["passages"]), (2, 1))
            self.assertEqual(store.search("Python", self.encoder, authorized_ids={"B"}), [])

    def test_staging_cannot_be_searched_or_linked_accidentally(self):
        with closing(VectorStore(self.path, linked=False)) as store:
            with self.assertRaises(PermissionError):
                store.search("SQL", self.encoder, authorized_ids={"B"})
            with self.assertRaises(ValueError):
                store.sync([entry()], self.encoder)
            with self.assertRaises(ValueError):
                store.sync([], self.encoder)

    def test_failed_embedding_keeps_previous_entries(self):
        with closing(VectorStore(self.path, linked=True)) as store:
            store.sync([entry()], self.encoder)
            broken = Mock()
            broken.embed.side_effect = RuntimeError("stopped")
            with self.assertRaises(RuntimeError):
                store.sync([entry("other")], broken)
            self.assertEqual(store.collection.get()["ids"], [entry().key()])


@unittest.skipUnless((DIRECTORY / WEIGHTS).is_file(), "Install local E5 assets to run bilingual test")
class SemanticTests(unittest.TestCase):
    def test_multilingual_nearest_passages(self):
        encoder = Encoder()
        docs = encoder.embed(["Developed financial reporting dashboards for a bank.",
                              "Enseignement du piano et du violon au conservatoire.",
                              "Built web applications using React and FastAPI."])
        queries = encoder.embed(["Création de tableaux de bord financiers dans une banque",
                                 "Music lessons", "Programmation d'applications web"], query=True)
        self.assertEqual(docs.shape, (3, 384))
        np.testing.assert_allclose(np.linalg.norm(docs, axis=1), 1, atol=1e-5)
        self.assertEqual((queries @ docs.T).argmax(axis=1).tolist(), [0, 1, 2])
