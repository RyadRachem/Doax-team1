"""E-mail language from the candidate's CV: French or English, French for anything else."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CandidateDocument, CvProfile

FALLBACK = "fr"


def email_language(cv_language: str | None) -> str:
    code = (cv_language or "").strip().lower()
    if code.startswith("en"):
        return "en"
    if code.startswith("fr"):
        return "fr"
    return FALLBACK  # missing, unknown or another language


def cv_languages(db: Session, application_ids: list[int]) -> dict[int, str | None]:
    """Language of each application's latest CV profile (None when no CV was imported)."""
    out: dict[int, str | None] = dict.fromkeys(application_ids)
    if not application_ids:
        return out
    rows = db.execute(
        select(CvProfile.application_id, CvProfile.document_language)
        .join(CandidateDocument, CandidateDocument.id == CvProfile.document_id)
        .where(CvProfile.application_id.in_(application_ids))
        .order_by(CandidateDocument.uploaded_at, CvProfile.id)
    )
    for app_id, lang in rows:  # later rows win: the latest CV
        out[app_id] = lang
    return out
