"""Single-writer triggers. Only server-managed mappings can create searchable links."""
from contextlib import closing
import hmac
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile

from app.config import PIPELINE
from app.limits import demo, LIMITS
from app.audit import Audit, CURRENT, install_runs
from app.extraction.pdf_loader import MAX_BYTES, read_pdf
from .service import LOCK

SERVICE = SimpleNamespace(id="intake-service", role="service")


class Triggers:
    def __init__(self, intake, inbox, links=None):
        self.intake = intake
        self.inbox = Path(inbox)
        self.links = links or {}
        self.audit = Audit(intake.path)
        self.seen = {}

    def _ingest(self, path, link=None, expected=None):
        params = {"application_id":link.application_id,"document_id":link.document_id} if link else {}
        run = CURRENT.get()
        if run:
            row = self.intake.ingest_cv(path, link=link, expected=expected)
            run.action("index_cv", params, row["status"])
        else:
            run = self.audit.start(SERVICE, "Process PDF")
            with run.execute("ingest_cv", params) as result:
                row = self.intake.ingest_cv(path, link=link, expected=expected)
                result["summary"] = row["status"]
                if row["status"] == "failed":
                    result["status"] = "failed"
        row["processing_id"] = row["run_id"]
        row["run_id"] = run.id
        return row

    def process(self, path, expected=None):
        try:
            digest, _ = read_pdf(path)
        except (ValueError, OSError):
            return [self._ingest(path, expected=expected)]
        return [self._ingest(path, link=link, expected=expected or digest)
                for link in self.links.get(digest, [None])]

    def scan(self):
        if demo():
            raise ValueError("Folder ingestion disabled during demos")
        self.inbox.mkdir(parents=True, exist_ok=True)
        results = []
        for path in sorted(self.inbox.glob("*.pdf")):
            if path.is_symlink() or not path.is_file():
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            stamp = (stat.st_mtime_ns, stat.st_size)
            if self.seen.get(path) != stamp:
                rows = self.process(path)
                results.extend(rows)
                if all(r["status"] != "failed" for r in rows):
                    self.seen[path] = stamp
        return results

    def _file(self, name):
        path = self.inbox / name
        if not name or Path(name).name != name or ":" in name or path.is_symlink() or not path.is_file():
            raise ValueError("Unknown inbox file")
        return path

    def document_created(self, event):
        if event["type"] != "document.created" or event["version"] != PIPELINE.event_schema_version:
            raise ValueError("Unknown event")
        path = self._file(event["filename"])
        digest = event["document_sha256"]
        link, = [item for item in self.links.get(digest, []) if item.document_id == event["document_id"]
                 and item.application_id == event["application_id"]]
        return self._ingest(path, link=link, expected=digest)

    def request_cv_ingestion(self, actor, filename, request="Ingest CV"):
        """actor must come from authenticated server context. No model-controlled role."""
        if actor.role != "recruiter":
            raise PermissionError()
        path = self._file(filename)
        digest, data = read_pdf(path)
        with LOCK, closing(self.intake.connect()) as db:
            found = db.execute("SELECT 1 FROM cv_profiles WHERE source_sha256=?", (digest,)).fetchone()
            targets = [link.model_dump() for link in self.links.get(digest, [])]
            run = self.audit.start(actor, request, pending=("ingest_cv", [filename,digest,targets]))
            run.action("request_cv_ingestion", {"filename":filename,"size":len(data),"duplicate":bool(found)},
                       "Awaiting recruiter confirmation")
        return dict(status="pending", pending_action_id=run.key, run_id=run.id, filename=filename,
                    size=len(data), duplicate=bool(found))

    def confirm(self, actor, key):
        with LOCK:
            if actor.role != "recruiter":
                raise PermissionError()
            run, (filename,digest,targets) = self.audit.claim(actor, key, "ingest_cv")
            with run.execute("ingest_cv", {"filename":filename}) as result:
                if targets != [link.model_dump() for link in self.links.get(digest, [])]:
                    raise ValueError("Document mapping changed")
                rows = self.process(self._file(filename), expected=digest)
                result["summary"] = ", ".join(r["status"] for r in rows)
                if any(r["status"] == "failed" for r in rows):
                    result["status"] = "failed"
                return rows


def create_app(triggers, service_key, recruiter_dependency=None):
    if not service_key or len(service_key) < 24:
        raise ValueError("Configure a private ingestion service key")
    app = FastAPI()

    def trusted(authorization: str = Header(default="")):
        if not hmac.compare_digest(authorization.encode(), f"Bearer {service_key}".encode()):
            raise HTTPException(401)
        return SERVICE

    install_runs(app, triggers.audit, recruiter_dependency or trusted)

    @app.post("/agent/ingest", dependencies=[Depends(trusted)])
    def upload(files: list[UploadFile] = File(...)):
        if len(files) > (1 if demo() else LIMITS.max_batch):
            raise HTTPException(413)
        results = []
        with TemporaryDirectory() as folder:
            for index, upload in enumerate(files):
                suffix = ".pdf" if (upload.filename or "").lower().endswith(".pdf") else ".invalid"
                path = Path(folder) / f"{index}{suffix}"
                path.write_bytes(upload.file.read(MAX_BYTES + 1))
                results.append(triggers.process(path))
        return results

    @app.post("/agent/events/document.created", dependencies=[Depends(trusted)])
    def event(body: dict):
        try:
            return triggers.document_created(body)
        except (KeyError, ValueError, TypeError, OSError):
            raise HTTPException(422, "Invalid event or mapping") from None

    if recruiter_dependency:
        @app.post("/agent/ingest/actions")
        def request_cv_ingestion(filename: str, actor=Depends(recruiter_dependency)):
            try:
                return triggers.request_cv_ingestion(actor, filename)
            except PermissionError:
                raise HTTPException(403) from None
            except (ValueError, OSError):
                raise HTTPException(422, "Invalid inbox file") from None

        @app.post("/agent/ingest/actions/{key}/confirm")
        def confirm(key: str, actor=Depends(recruiter_dependency)):
            try:
                return triggers.confirm(actor, key)
            except PermissionError:
                raise HTTPException(403) from None
            except ValueError:
                raise HTTPException(409) from None

    return app
