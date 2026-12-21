"""Publish each mock CV replacement with a complete private search snapshot."""
from contextlib import closing
from uuid import uuid4

from app.extraction.pdf_loader import read_pdf
from app.ingestion.source import parse_safe
from app.rag.chunker import chunks
from app.rag.hybrid import sync_linked
from app.rag.vector_store import Entry, VectorStore
from scripts.index_cvs import passage_evidence
from .history import append, body, latest, required


def replace_cv(backend, recruitment, application, document, path, actor, encoder, *, expected=0):
    digest, pdf = read_pdf(path)
    with backend.transaction() as db:
        old = latest(db, "cv", document)
        if old:
            if (old["recruitment"], body(old)["application"]) != (recruitment, application):
                raise ValueError("Cannot reassign a document")
            if body(old)["sha256"] == digest:
                return old["version"]
        snapshot = uuid4().hex
        data = dict(application=required(application), sha256=digest, snapshot=snapshot)
        version = append(db, "cv", document, recruitment, data, actor, expected)
        db.execute("INSERT INTO documents VALUES(?,?,?)", (document, version, pdf))
        rows = db.execute("""SELECT r.*,d.pdf FROM revisions r JOIN documents d USING(id,version)
            WHERE entity='cv' AND r.version=(SELECT MAX(version) FROM revisions
              WHERE entity='cv' AND id=r.id)""")
        entries = []
        for row in rows:
            info = body(row)
            pages, language, profile, _, _ = parse_safe(row["pdf"])
            parts = list(chunks(info["sha256"], pages))
            if not parts:
                raise ValueError("CV has no indexable passages")
            for part, proof in passage_evidence(parts, profile, pages):
                entries.append(Entry(part, language, info["application"], row["id"], proof, row["version"]))
        # Readers discover only committed snapshots. A failed build cannot publish partial results.
        folder = backend.root / snapshot
        with closing(VectorStore(folder/"chroma", linked=True)) as store:
            sync_linked(folder/"linked.sqlite3", entries, store, encoder)
        return version


def active_index(backend):
    with backend.transaction() as db:
        row = db.execute("SELECT * FROM revisions WHERE entity='cv' ORDER BY rowid DESC LIMIT 1").fetchone()
        return backend.root / body(row)["snapshot"]
