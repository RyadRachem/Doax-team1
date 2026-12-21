"""Maps a CandidateImport payload (docs/request.schema.json) onto the CV tables."""

import hashlib
import json

from app.models import (
    CandidateDocument,
    CvEducation,
    CvExperience,
    CvProfile,
    CvProject,
    CvSkillEvidence,
)


def payload_hash(profile: dict) -> str:
    """Stable hash of the normalized profile, to tell an unchanged re-import from a changed one."""
    return hashlib.sha256(
        json.dumps(profile, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def build_profile(
    payload: dict, application_id: int, doc: CandidateDocument, imported_by: int | None = None
) -> CvProfile:
    p = payload["profile"]
    return CvProfile(
        application_id=application_id,
        document_id=doc.id,
        schema_version=payload["schema_version"],
        document_sha256=payload["document_sha256"],
        document_language=payload["document_language"],
        contact=p.get("contact"),
        skills=p.get("skills", []),
        technologies=p.get("technologies", []),
        certifications=p.get("certifications", []),
        languages=p.get("languages", []),
        quality_flags=p.get("quality_flags", []),
        estimated_experience_months=p.get("estimated_experience_months"),
        stated_seniority=p.get("stated_seniority"),
        payload_hash=payload_hash(p),
        imported_by=imported_by,
        education=[
            CvEducation(
                position=i,
                qualification=e["qualification"],
                institution=e.get("institution"),
                graduation_year=e.get("graduation_year"),
            )
            for i, e in enumerate(p.get("education", []))
        ],
        experiences=[
            CvExperience(
                position=i,
                kind=e["kind"],
                title=e["title"],
                organization=e.get("organization"),
                start_date=e.get("start"),
                end_date=e.get("end"),
                responsibilities=e.get("responsibilities", []),
                technologies=e.get("technologies", []),
            )
            for i, e in enumerate(p.get("experiences", []))
        ],
        projects=[
            CvProject(
                position=i,
                name=x["name"],
                kind=x["kind"],
                description=x.get("description"),
                technologies=x.get("technologies", []),
            )
            for i, x in enumerate(p.get("projects", []))
        ],
        skill_evidence=[
            CvSkillEvidence(
                position=i,
                skill=s["skill"],
                evidence_type=s["evidence_type"],
                page=s["page"],
                chunk_id=s["chunk_id"],
                quotation=s["quotation"],
                confidence=s.get("confidence"),
                duration_months=s.get("duration_months"),
            )
            for i, s in enumerate(p.get("skill_evidence", []))
        ],
    )
