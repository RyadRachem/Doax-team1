"""Index the CVs of one recruitment into the linked evidence index, with the recruiter's own token.

The backend decides what may be read (GET /requests/{id}/agent-access, the same scope the evidence search
uses). Each CV of those applications is downloaded with the same token and indexed under the backend's own
application and document ids, so a search, always filtered by the authorized ids, never returns another
job's CV, and the same person's CVs for two jobs stay two separate documents. Nothing is sent to a model:
extraction is local (Intake without llm), and no profile is pushed back to the backend.
"""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import httpx

from app.extraction.exports import Link
from app.extraction.profile import TOOL_PATTERNS
from app.ingestion.service import Intake
from app.rag.vector_store import VectorStore
from app.roles.access import AccessControl
from app.roles.backend import BackendError

STATES = """CREATE TABLE IF NOT EXISTS live_states(
 application TEXT, document TEXT, sha256 TEXT, status TEXT, reason TEXT, updated_at TEXT,
 PRIMARY KEY(application, document))"""
ID = re.compile(r"^[A-Za-z0-9_-]{1,100}$")
SAFE_REASONS = {"encrypted", "invalid_extension", "too_large", "invalid_header", "invalid_pdf", "oversize_scan",
                "oversize_text", "no_readable_text", "no_indexable_passages", "ocr_unavailable", "digest_mismatch",
                "unsupported_format", "download_failed"}


def searchable(skills):
    """Job skills the evidence search recognizes (local technology vocabulary)."""
    return [s for s in skills if any(p.fullmatch(" ".join(s.split())) for p in TOOL_PATTERNS.values())]


class LiveCvIndex:
    def __init__(self, root: Path, encoder, backend):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.store = VectorStore(self.root / "chroma", linked=True)
        self.path = self.root / (self.store.collection.name + ".sqlite3")
        self.intake = Intake(encoder, root=self.root, store=self.store)
        self.encoder, self.backend = encoder, backend
        self.control = AccessControl(backend)
        with closing(self.intake.connect()) as db, db:
            db.execute(STATES)

    def close(self):
        self.store.close()

    def _scope(self, token, request_id):
        if not ID.fullmatch(request_id or ""):
            raise BackendError("not_found")
        me = self.control.identity(token)
        access = self.control.scope(token, me, request_id)
        return access, self.control.available(access)

    def _states(self, ids):
        with closing(self.intake.connect()) as db:
            rows = db.execute("SELECT * FROM live_states").fetchall()
        by_app = {}
        for row in rows:
            if row["application"] in ids:
                by_app.setdefault(row["application"], []).append(dict(
                    document_id=row["document"], status=row["status"], reason=row["reason"],
                    updated_at=row["updated_at"]))
        return [dict(application_id=a, documents=by_app.get(a, [])) for a in sorted(ids)]

    def status(self, token, request_id):
        access, tools = self._scope(token, request_id)
        ids = set(access.authorized_ids)
        return dict(request_id=request_id, stage=access.stage, tools=tools,
                    allowed_skills=access.allowed_skills, searchable_skills=searchable(access.allowed_skills),
                    applications=self._states(ids) if tools else [])

    def _save(self, application, document, sha, status, reason=None):
        with closing(self.intake.connect()) as db, db:
            db.execute("INSERT OR REPLACE INTO live_states VALUES(?,?,?,?,?,?)",
                       (application, document, sha, status, reason, datetime.now(timezone.utc).isoformat()))

    def _known(self, application, document, sha):
        with closing(self.intake.connect()) as db:
            row = db.execute("SELECT sha256,status FROM live_states WHERE application=? AND document=?",
                             (application, document)).fetchone()
        return row is not None and row["sha256"] == sha and row["status"] == "indexed"

    def sync(self, token, request_id):
        """Index the CVs that are new or changed. Only for a user who may search this request now."""
        access, tools = self._scope(token, request_id)
        if "search_cvs" not in tools:
            raise BackendError("forbidden")
        counts = dict(indexed=0, unchanged=0, failed=0, no_cv=0)
        with self.backend._client(token) as client, TemporaryDirectory() as folder:
            for app_id in sorted(set(access.authorized_ids)):
                if not ID.fullmatch(app_id):
                    raise BackendError("unexpected_response")
                application = self._get(client, f"/applications/{app_id}")
                if application.get("id") != app_id:
                    raise BackendError("unexpected_response")
                cvs = [d for d in application.get("documents") or [] if d.get("doc_type") == "cv"]
                if not cvs:
                    counts["no_cv"] += 1
                    continue
                for doc in cvs:
                    doc_id, sha = str(doc.get("id") or ""), str(doc.get("sha256") or "")
                    if not ID.fullmatch(doc_id) or not re.fullmatch(r"[a-f0-9]{64}", sha):
                        raise BackendError("unexpected_response")
                    if self._known(app_id, doc_id, sha):
                        counts["unchanged"] += 1
                        continue
                    status, reason = self._index(client, folder, app_id, doc, sha)
                    self._save(app_id, doc_id, sha, status, reason)
                    counts[status] += 1
        return dict(self.status(token, request_id), summary=counts)

    @staticmethod
    def _get(client, path):
        try:
            response = client.get(path)
        except httpx.HTTPError:
            raise BackendError("backend_unavailable") from None
        if response.status_code != 200:
            codes = {401: "unauthenticated", 403: "forbidden", 404: "not_found", 429: "rate_limited"}
            raise BackendError(codes.get(response.status_code, "backend_unavailable"))
        return response.json()

    def _index(self, client, folder, app_id, doc, sha):
        is_pdf = (doc.get("content_type") or "").lower() == "application/pdf" or \
            (doc.get("original_filename") or "").lower().endswith(".pdf")
        if not is_pdf:
            return "failed", "unsupported_format"
        try:
            response = client.get(f"/applications/{app_id}/documents/{doc['id']}/content")
        except httpx.HTTPError:
            return "failed", "download_failed"
        if response.status_code != 200:
            return "failed", "download_failed"
        path = Path(folder) / f"{doc['id']}.pdf"
        path.write_bytes(response.content)
        row = self.intake.ingest_cv(path, link=Link(application_id=app_id, document_id=doc["id"],
                                                    document_sha256=sha))
        if row["status"] == "failed":
            reason = next((f for f in row["quality_flags"] if f in SAFE_REASONS), "processing_failed")
            return "failed", reason
        return "indexed", None
