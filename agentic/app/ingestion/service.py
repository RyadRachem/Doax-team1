"""One serialized writer for the intake database and its separate search collections."""
from contextlib import closing, nullcontext
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from threading import RLock
from time import sleep
from uuid import uuid4

import httpx

from app.config import PIPELINE
from app.audit import CURRENT
from app.guardrails import POLICY, MARKER
from app.core.gateway import GatewayError
from app.extraction.exports import Link
from app.extraction.pdf_loader import read_pdf
from app.extraction.profile import technologies
from app.prompts.loader import load_prompt
from app.rag.chunker import Chunk, chunks
from app.rag.hybrid import sync_linked
from app.rag.vector_store import Entry, VectorStore
from app.schemas.candidate import CandidateImport, CandidateProfile, ImportReceipt
from scripts.index_cvs import passage_evidence
from .source import parse_safe

ROOT = Path(__file__).resolve().parents[2]
LOCK = RLock()
SCHEMA = """
CREATE TABLE IF NOT EXISTS cv_profiles(
 id INTEGER PRIMARY KEY, source_sha256 TEXT, extraction_schema_version TEXT, prompt_version INTEGER,
 model TEXT, language TEXT, profile TEXT, pages TEXT, parts TEXT, chunk_size INTEGER, flags TEXT,
 UNIQUE(source_sha256,extraction_schema_version,prompt_version,model));
CREATE TABLE IF NOT EXISTS candidate_evidence(
 profile_id INTEGER, source_sha256 TEXT, extraction_schema_version TEXT, prompt_version INTEGER,
 model TEXT, evidence TEXT);
CREATE TABLE IF NOT EXISTS active(
 application TEXT, document TEXT, profile_id INTEGER, imported INTEGER, PRIMARY KEY(application,document));
CREATE TABLE IF NOT EXISTS processing(
 id INTEGER PRIMARY KEY, source_sha256 TEXT, status TEXT, quality_flags TEXT, tokens_used INTEGER,
 run_id TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS link_versions(
 application TEXT, document TEXT, version INTEGER, PRIMARY KEY(application,document));
"""


def post_import(client, record):
    data = record.model_dump_json(exclude_none=True)
    headers = {"Idempotency-Key": sha256(data.encode()).hexdigest(), "Content-Type": "application/json"}
    for attempt in range(3):
        try:
            response = client.post("/api/internal/candidates/import", content=data, headers=headers,
                                   follow_redirects=False, timeout=10)
            if response.status_code in (200, 201):
                receipt = ImportReceipt.model_validate_json(response.content)
                if (receipt.application_id, receipt.document_id) != (record.application_id, record.document_id):
                    raise ValueError("wrong_receipt")
                return
            if response.status_code not in (429, 502, 503, 504):
                raise ValueError("import_rejected")
        except httpx.TransportError:
            pass
        if attempt < 2:
            sleep(0.2 * 2**attempt)
    raise ValueError("import_unavailable")


class Intake:
    def __init__(self, encoder, *, root=ROOT / "data" / "intake", llm=None, backend=None,
                 budget=0, schema=PIPELINE.extraction_schema_version, store=None):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "profiles.sqlite3"
        self.encoder, self.llm, self.backend = encoder, llm, backend
        # Optional long-lived linked collection under root/"chroma", shared with a search service in the same
        # process: closing a second Chroma client on the same folder would also close the one it searches with.
        self.store = store
        self.budget = budget
        self.prompt = load_prompt("cv_profile_extraction")
        self.schema = schema
        self.model = llm.transport.model if llm else "local-rules"
        with closing(self.connect()) as db:
            db.executescript(SCHEMA)

    def connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        return db

    def _assist(self, profile, parts, run):
        # Only allowlisted technology names, section types and page numbers leave this machine.
        lines = [{"page": c.page, "section": c.section, "text": ", ".join(technologies(c.text))}
                 for c in parts if technologies(c.text)]
        if not lines:
            return 0
        payload = json.dumps({"passages": lines, "schema": CandidateProfile.model_json_schema()})
        reserve = len(payload.encode()) + len((self.prompt.text+POLICY+MARKER).encode()) + 2304
        if self.budget < reserve:
            raise ValueError("budget_exhausted")
        self.budget -= reserve
        from app.llm import LLM
        client = LLM(self.llm.transport, database=self.llm.database, run_id=run)
        result = client.call(prompt_name=self.prompt.name, prompt_version=self.prompt.version,
                             user_input=payload, validate=CandidateProfile.model_validate_json)
        answer = CandidateProfile.model_validate_json(result.text)
        supported = {name for c in parts for name in technologies(c.text)}
        for name in answer.technologies:
            if name in supported and name not in profile.technologies:
                profile.technologies.append(name)
        with closing(sqlite3.connect(client.database)) as db:
            used = db.execute("SELECT input_tokens+output_tokens FROM llm_call_log WHERE run_id=?", (run,)).fetchone()[0]
        if used is not None:
            self.budget += reserve - used
        return used

    def _extract(self, db, digest, data, run, flags):
        key = (digest, self.schema, self.prompt.version, self.model)
        row = db.execute("""SELECT * FROM cv_profiles WHERE source_sha256=? AND extraction_schema_version=?
                          AND prompt_version=? AND model=?""", key).fetchone()
        if row:
            flags.extend(json.loads(row["flags"]))
            return row, 0, True
        pages, lang, profile, pii, warnings = parse_safe(data)
        flags.extend(warnings)
        parts = list(chunks(digest, pages))
        if not parts:
            raise ValueError("no_indexable_passages")
        words = set(" ".join(c.text for c in parts).casefold().split())
        for old in db.execute("SELECT parts FROM cv_profiles WHERE source_sha256<>?", (digest,)):
            other = set(" ".join(c["text"] for c in json.loads(old[0])).casefold().split())
            if len(words & other) >= .8 * len(words | other):
                flags.append("near_duplicate")
                break
        used = self._assist(profile, parts, run) if self.llm and "injection_suspected" not in flags else 0
        profile.contact = pii
        flags.extend(profile.quality_flags)
        with db:
            pid = db.execute("""INSERT INTO cv_profiles VALUES(NULL,?,?,?,?,?,?,?,?,?,?)""",
                             (*key, lang, profile.model_dump_json(), json.dumps(pages),
                              json.dumps([asdict(c) for c in parts]), PIPELINE.chunk_size,
                              json.dumps(flags))).lastrowid
            db.executemany("INSERT INTO candidate_evidence VALUES(?,?,?,?,?,?)",
                           [(pid, *key, e.model_dump_json()) for e in profile.skill_evidence])
        return db.execute("SELECT * FROM cv_profiles WHERE id=?", (pid,)).fetchone(), used, False

    def rebuild(self, *, linked, version=None):
        shared = self.store if linked and version is None else None
        with LOCK, closing(self.connect()) as db, (nullcontext(shared) if shared is not None else closing(VectorStore(
                self.root / "chroma", linked=linked, chunk_version=version))) as store:
            entries = []
            for row in db.execute("""SELECT p.*, a.application, a.document FROM active a
                    JOIN cv_profiles p ON a.profile_id=p.id WHERE (a.application!='')=?""", (linked,)):
                pages = json.loads(row["pages"])
                parts = ([Chunk(**c) for c in json.loads(row["parts"])]
                         if row["chunk_size"] == PIPELINE.chunk_size else list(chunks(row["source_sha256"], pages)))
                profile = CandidateProfile.model_validate_json(row["profile"])
                for part, proof in passage_evidence(parts, profile, pages):
                    entries.append(Entry(part, row["language"], row["application"],
                                         row["document"] if linked else "", proof))
            sidecar = self.root / (store.collection.name + ".sqlite3")
            if not entries:
                if linked and sidecar.exists():
                    with closing(sqlite3.connect(sidecar)) as index, index:
                        index.execute("DELETE FROM ready")
                        index.execute("DELETE FROM passages")
                        index.execute("DELETE FROM proofs")
                        index.execute("INSERT INTO terms(terms) VALUES ('delete-all')")
                keys = store.collection.get(include=[])["ids"]
                for i in range(0, len(keys), 500):
                    store.collection.delete(ids=keys[i:i+500])
            elif linked:
                sync_linked(sidecar, entries, store, self.encoder)
            else:
                store.sync(entries, self.encoder)
            return {"collection": store.collection.name, "passages": len(entries)}

    def remove(self, application, document):
        with LOCK, closing(self.connect()) as db:
            with db:
                db.execute("DELETE FROM active WHERE application=? AND document=?", (application, document))
            return self.rebuild(linked=bool(application))

    def ingest_cv(self, file, *, link: Link | None = None, expected=None):
        with LOCK, closing(self.connect()) as db:
            flags, used, digest, run = [], 0, None, uuid4().hex
            try:
                digest, data = read_pdf(Path(file))
                if (expected and digest != expected) or (link and digest != link.document_sha256):
                    raise ValueError("digest_mismatch")
                app, doc = (link.application_id, link.document_id) if link else ("", digest)
                row, used, reused = self._extract(db, digest, data, run, flags)
                previous = db.execute("SELECT * FROM active WHERE application=? AND document=?", (app, doc)).fetchone()
                same = previous and previous["profile_id"] == row["id"]
                if reused:
                    flags.append("duplicate")
                if not same or previous["imported"] < 0:
                    with db:
                        db.execute("INSERT OR REPLACE INTO active VALUES(?,?,?,-1)", (app, doc, row["id"]))
                        if not same:
                            version = db.execute("""INSERT INTO link_versions VALUES(?,?,1)
                                ON CONFLICT(application,document) DO UPDATE SET version=version+1
                                RETURNING version""", (app,doc)).fetchone()[0]
                            trace = CURRENT.get()
                            if trace and trace.key:
                                trace.changed(db, "active_cv", json.dumps([app,doc]), version-1, version)
                    self.rebuild(linked=bool(link))
                    with db:
                        db.execute("UPDATE active SET imported=0 WHERE application=? AND document=?", (app, doc))
                    status = "linked" if link else "staged"
                else:
                    status = "skipped"
                if link and self.backend and not (same and previous["imported"] == 1):
                    profile = CandidateProfile.model_validate_json(row["profile"])
                    profile.contact = None
                    record = CandidateImport(schema_version="1.0", **link.model_dump(),
                                             document_language=row["language"], profile=profile)
                    post_import(self.backend, record)
                    with db:
                        db.execute("UPDATE active SET imported=1 WHERE application=? AND document=?", (app, doc))
                    status = "imported"
            except Exception as exc:
                safe = {"encrypted", "invalid_extension", "too_large", "invalid_header", "invalid_pdf",
                        "oversize_scan", "oversize_text", "no_readable_text", "no_indexable_passages",
                        "ocr_unavailable", "digest_mismatch", "budget_exhausted", "import_rejected",
                        "import_unavailable", "wrong_receipt"}
                status = "failed"
                flags.append(str(exc) if str(exc) in safe else type(exc).__name__)
                if isinstance(exc, GatewayError):
                    used = None
            with db:
                db.execute("INSERT INTO processing(source_sha256,status,quality_flags,tokens_used,run_id) VALUES(?,?,?,?,?)",
                           (digest, status, json.dumps(flags), used, run))
            return dict(status=status, quality_flags=flags, tokens_used=used, run_id=run)
