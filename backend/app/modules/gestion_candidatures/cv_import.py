"""POST /api/internal/candidates/import (CV import contract v1.0, docs/README.md).

Checks, in order: payload against the JSON Schema (422, paths and codes only, never values);
the application and the document exist and belong together (404); the digest is the stored
file's (409); every skill-evidence quotation appears on its page of the PDF (422). Then the
profile is written in one transaction: 201 imported, 200 unchanged for an identical re-import,
409 for a different extraction of an already imported version (never overwritten).
"""

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import independent_session
from app.core.errors import AppError, not_found
from app.models import Application, Candidate, CandidateDocument, CvProfile, JobPosting
from app.services import audit, storage
from app.services.cv_profile import build_profile, payload_hash

_SCHEMA = Path(__file__).resolve().parents[2] / "contracts" / "cv_import_request.schema.json"


@lru_cache
def _validator() -> Draft202012Validator:
    return Draft202012Validator(json.loads(_SCHEMA.read_text(encoding="utf-8")))


def _precise(e):
    """`anyOf` (nullable fields) hides the real failure: report the most relevant sub-error."""
    while e.context:
        # The "or null" branch only fails on type: the other branch says what is wrong.
        specific = [c for c in e.context if c.validator != "type"]
        e = best_match(specific or e.context)
    return e


def validate_payload(payload) -> None:
    errors = sorted(
        (_precise(e) for e in _validator().iter_errors(payload)),
        key=lambda e: [str(p) for p in e.absolute_path],
    )
    if errors:
        raise AppError(
            422,
            "validation_error",
            "Invalid request",
            [
                {"path": ".".join(str(p) for p in e.absolute_path) or "body", "code": e.validator}
                for e in errors[:50]
            ],
        )


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"-\s*\n\s*", "", text)  # words hyphenated across lines
    return re.sub(r"\s+", " ", text).strip()


def check_quotations(doc: CandidateDocument, evidence: list[dict]) -> None:
    """Each quotation must appear on its stated page (PDF only; other formats have no pages)."""
    if not evidence or doc.content_type != "application/pdf" or not doc.storage_key:
        return
    from pypdf import PdfReader

    try:
        reader = PdfReader(storage.path_for(doc.storage_key))
        pages = [_norm(p.extract_text() or "") for p in reader.pages]
    except Exception:
        raise AppError(
            422, "unreadable_document", "The stored PDF could not be read to verify quotations"
        ) from None
    bad = []
    for i, ev in enumerate(evidence):
        page = ev["page"]
        if page > len(pages) or _norm(ev["quotation"]) not in pages[page - 1]:
            bad.append({"path": f"profile.skill_evidence.{i}.quotation", "code": "quote_not_found"})
    if bad:
        raise AppError(422, "validation_error", "Invalid request", bad)


def _receipt(status: str, cand: Candidate, app: Application, doc, posting: JobPosting) -> dict:
    return {
        "status": status,
        "candidate_id": cand.public_id,
        "application_id": app.public_id,
        "document_id": doc.public_id,
        "job_id": posting.public_id,
    }


def _record_conflict(service: str, app_pid: str, doc_pid: str, reason: str) -> None:
    """Survives the 409 rollback (D6)."""
    with independent_session() as s:
        audit.record(
            s,
            actor_id=None,
            action="profile_conflict",
            entity_type="document",
            entity_id=doc_pid,
            after={"application": app_pid, "reason": reason, "service": service},
        )


def import_profile(db: Session, payload, service: str) -> tuple[int, dict]:
    validate_payload(payload)
    row = db.execute(
        select(Application, Candidate, JobPosting, CandidateDocument)
        .join(Candidate, Candidate.id == Application.candidate_id)
        .join(JobPosting, JobPosting.id == Application.posting_id)
        .join(CandidateDocument, CandidateDocument.application_id == Application.id)
        .where(
            Application.public_id == payload["application_id"],
            CandidateDocument.public_id == payload["document_id"],
        )
        .with_for_update(of=CandidateDocument)
    ).first()
    if row is None:
        raise not_found("Unknown application or document, or they do not belong together")
    app, cand, posting, doc = row
    if payload["document_sha256"] != doc.sha256:
        _record_conflict(service, app.public_id, doc.public_id, "digest_mismatch")
        raise AppError(
            409, "digest_mismatch", "The digest does not match the stored document of this ID"
        )
    existing = db.scalar(
        select(CvProfile).where(CvProfile.application_id == app.id, CvProfile.document_id == doc.id)
    )
    digest = payload_hash(payload["profile"])
    if existing is not None:
        if (
            existing.payload_hash == digest
            and existing.document_language == payload["document_language"]
        ):
            return 200, _receipt("unchanged", cand, app, doc, posting)
        _record_conflict(service, app.public_id, doc.public_id, "changed_extraction")
        raise AppError(
            409,
            "profile_conflict",
            "This CV version was already imported with a different extraction; review needed",
        )
    check_quotations(doc, payload["profile"].get("skill_evidence", []))
    profile = build_profile(payload, app.id, doc)
    db.add(profile)
    # Fill only what the backend does not know yet: verified values are never overwritten.
    contact = payload["profile"].get("contact") or {}
    for field in ("full_name", "phone", "city"):
        if getattr(cand, field) is None and contact.get(field):
            setattr(cand, field, contact[field])
    db.flush()
    audit.record(
        db,
        actor_id=None,
        action="cv_imported",
        entity_type="document",
        entity_id=doc.public_id,
        after={"application": app.public_id, "profile": profile.public_id, "service": service},
    )
    return 201, _receipt("imported", cand, app, doc, posting)


def documents_by_digest(db: Session, sha256: str) -> list[dict]:
    """One row per application that holds a file with these exact bytes (decision 1)."""
    if not re.fullmatch(r"[a-f0-9]{64}", sha256):
        raise AppError(
            422, "validation_error", "Invalid request", [{"path": "sha256", "code": "pattern"}]
        )
    rows = db.execute(
        select(CandidateDocument, Application, JobPosting)
        .join(Application, Application.id == CandidateDocument.application_id)
        .join(JobPosting, JobPosting.id == Application.posting_id)
        .where(CandidateDocument.sha256 == sha256)
        .order_by(CandidateDocument.id)
    ).all()
    return [
        {
            "application_id": a.public_id,
            "document_id": d.public_id,
            "job_id": p.public_id,
            "doc_type": d.doc_type,
            "content_type": d.content_type,
        }
        for d, a, p in rows
    ]


def document_for_service(db: Session, document_public_id: str) -> CandidateDocument:
    doc = db.scalar(
        select(CandidateDocument).where(CandidateDocument.public_id == document_public_id)
    )
    if doc is None or not doc.storage_key:
        raise not_found("Document not found")
    return doc
