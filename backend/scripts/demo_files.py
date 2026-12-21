"""Real CV files for the demo seeds (cahier: "les CV sont déjà disponibles et associés aux offres").

A seeded CandidateDocument gets an actual PDF in the document storage, so download, search and
the import contract work on demo data the same way as on uploaded files. Idempotent: a document
whose file is already stored is left alone.
"""

import io
from pathlib import Path

from reportlab.pdfgen import canvas
from sqlalchemy import update

from app.core.errors import AppError
from app.models import CandidateDocument, CvProfile
from app.services import storage

_BACKEND = Path(__file__).resolve().parents[1]
_DOCS = _BACKEND.parent / "docs"
_CONTRACTS = _BACKEND / "app" / "contracts"


def example(name: str) -> Path:
    """docs/<name>.example.json, or its copy shipped in app/contracts/ (the Docker image has no
    docs/ folder). tests/test_cv_import_api.py checks that the copies match."""
    in_docs = _DOCS / f"{name}.example.json"
    return in_docs if in_docs.is_file() else _CONTRACTS / f"cv_import_{name}.example.json"


def demo_pdf(*pages: str) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for text in pages:
        y = 800
        for line in text.split("\n"):
            c.drawString(50, y, line)
            y -= 16
        c.showPage()
    c.save()
    return buf.getvalue()


def has_file(doc: CandidateDocument) -> bool:
    if not doc.storage_key:
        return False
    try:
        storage.path_for(doc.storage_key)
    except AppError:
        return False
    return True


def attach_pdf(db, doc: CandidateDocument, *pages: str) -> bool:
    """Stores the PDF for `doc` unless it already has a file. Returns True when it stored one.
    Profiles extracted from this document follow the new digest."""
    if has_file(doc):
        return False
    stored = storage.save(demo_pdf(*pages), doc_type=doc.doc_type)
    doc.storage_key = stored.storage_key
    doc.sha256 = stored.sha256
    doc.size_bytes = stored.size_bytes
    doc.content_type = stored.content_type
    db.execute(
        update(CvProfile)
        .where(CvProfile.document_id == doc.id)
        .values(document_sha256=stored.sha256)
    )
    db.flush()
    return True
