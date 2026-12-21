"""Loads the CV import example from docs/ into the database (dev only, idempotent).

Creates what the import contract expects to exist already (job, candidate, application,
CV document) with the IDs used in docs/request.example.json and docs/response.example.json,
then stores the extracted profile.

Usage (from backend/):  python scripts/seed_cv_demo.py [path/to/request.json]
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# The PDF text quotes every evidence passage of docs/request.example.json (the import checks it).
CV_PAGES = (
    "Demo Candidate - Oran\nStagiaire data, Banque Exemple (2024)\n"
    "Création de tableaux de bord Power BI pour la banque.",
    "Projets\nProjet universitaire : analyse de ventes en SQL.",
)

from sqlalchemy import select  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.database import new_session  # noqa: E402
from app.models import (  # noqa: E402
    Application,
    Candidate,
    CandidateDocument,
    CvProfile,
    JobPosting,
    RecruitmentRequest,
    Role,
    User,
)
from app.services.cv_profile import build_profile  # noqa: E402
from scripts.demo_files import attach_pdf, example  # noqa: E402

REQUEST_JSON = example("request")
RECEIPT_JSON = example("response")


def get_or_create(db, model, public_id: str, **fields):
    row = db.scalar(select(model).where(model.public_id == public_id))
    if row is None:
        row = model(public_id=public_id, **fields)
        db.add(row)
        db.flush()
    return row


def main() -> None:
    if get_settings().app_env == "prod":
        sys.exit("refusing to load demo CV data in prod")
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else REQUEST_JSON
    payload = json.loads(source.read_text("utf-8"))
    receipt = json.loads(RECEIPT_JSON.read_text("utf-8"))

    db = new_session()
    try:
        manager = db.scalar(select(User).where(User.role == Role.MANAGER).order_by(User.id))
        if manager is None:
            sys.exit("no manager user: run scripts/seed.py first")

        req = get_or_create(
            db,
            RecruitmentRequest,
            "req_demo_cv_01",
            manager_id=manager.id,
            title="Data analyst (demo CV import)",
            status="approved",
        )
        posting = get_or_create(
            db,
            JobPosting,
            receipt["job_id"],
            request_id=req.id,
            title=req.title,
            status="approved",
            required_documents=["cv"],
        )
        contact = payload["profile"].get("contact") or {}
        cand = get_or_create(
            db,
            Candidate,
            receipt["candidate_id"],
            full_name=contact.get("full_name"),
            email=contact.get("email"),
            phone=contact.get("phone"),
            city=contact.get("city"),
        )
        app = get_or_create(
            db,
            Application,
            payload["application_id"],
            candidate_id=cand.id,
            posting_id=posting.id,
        )
        doc = get_or_create(
            db,
            CandidateDocument,
            payload["document_id"],
            application_id=app.id,
            doc_type="cv",
            sha256=payload["document_sha256"],
            original_filename="cv_demo_01.pdf",
            content_type="application/pdf",
        )
        if attach_pdf(db, doc, *CV_PAGES):
            print(f"stored: CV file for {doc.public_id}")
        payload["document_sha256"] = doc.sha256

        exists = db.scalar(
            select(CvProfile).where(
                CvProfile.application_id == app.id, CvProfile.document_id == doc.id
            )
        )
        if exists:
            print(f"unchanged: profile {exists.public_id} already imported")
        else:
            prof = build_profile(payload, app.id, doc)
            db.add(prof)
            db.flush()
            print(f"imported: profile {prof.public_id}")
        db.commit()
        print(
            json.dumps(
                {
                    "candidate_id": cand.public_id,
                    "application_id": app.public_id,
                    "document_id": doc.public_id,
                    "job_id": posting.public_id,
                }
            )
        )
    finally:
        db.close()


if __name__ == "__main__":
    main()
