"""Candidates, applications, CV documents and extracted CV profiles.

Tables derived from the CV import contract v1.0 (docs/request.schema.json):
one `cv_profiles` row per imported CV version, with its lists in child tables.
"""

from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.ids import new_public_id
from app.models.base import Base, TimestampMixin
from app.models.posting import DOCUMENT_TYPES

PARTIAL_DATE = "'^[0-9]{4}(-(0[1-9]|1[0-2]))?$'"
EXPERIENCE_KINDS = ("employment", "internship", "freelance", "unknown")
PROJECT_KINDS = ("professional", "academic", "personal", "unknown")
EVIDENCE_TYPES = ("professional_project", "academic_project", "training_only", "mentioned_only")
QUALITY_FLAGS = (
    "partial_extraction",
    "ambiguous_dates",
    "unknown_language",
    "needs_ocr",
    "unverified_evidence",
)
APPLICATION_STATUSES = (
    "received",
    "screening",
    "shortlisted",
    "evaluated",
    "rejected",
    "withdrawn",
    "hired",
)
CLASSIFICATIONS = ("priority", "possible", "unsuitable")
APPLICATION_SOURCES = ("public_form", "recruiter")


def _in(values: tuple[str, ...]) -> str:
    return "(" + ",".join(f"'{v}'" for v in values) + ")"


class Candidate(TimestampMixin, Base):
    """The person. Contact fields are restricted: never indexed for search, sent to LLMs or logged.
    They hold verified backend values; an import never overwrites them."""

    __tablename__ = "candidates"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(40), unique=True, default=lambda: new_public_id("cand")
    )
    full_name: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(254), index=True)
    phone: Mapped[str | None] = mapped_column(String(40))
    city: Mapped[str | None] = mapped_column(String(120))
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")


class Application(TimestampMixin, Base):
    """A candidate applying to one job posting. The import resolves candidate and job from here."""

    __tablename__ = "applications"
    __table_args__ = (
        CheckConstraint(f"status IN {_in(APPLICATION_STATUSES)}", name="status"),
        UniqueConstraint("candidate_id", "posting_id", name="uq_applications_candidate_posting"),
        CheckConstraint(
            f"classification IS NULL OR classification IN {_in(CLASSIFICATIONS)}",
            name="classification",
        ),
        CheckConstraint(f"source IN {_in(APPLICATION_SOURCES)}", name="source"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(40), unique=True, default=lambda: new_public_id("app")
    )
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id"), index=True)
    posting_id: Mapped[int] = mapped_column(ForeignKey("job_postings.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="received")
    # How the application arrived; channel is free text (e.g. "LinkedIn", "salon").
    source: Mapped[str] = mapped_column(String(20), default="recruiter", server_default="recruiter")
    channel: Mapped[str | None] = mapped_column(String(120))
    cover_message: Mapped[str | None] = mapped_column(Text)
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Stage 5 sorting by the recruiter (not a decision).
    classification: Mapped[str | None] = mapped_column(String(20))
    screening_note: Mapped[str | None] = mapped_column(Text)
    # Stage 6 decision (shortlist / reject), justification mandatory.
    decision_reason: Mapped[str | None] = mapped_column(Text)
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")


class CandidateDocument(Base):
    """One uploaded file of one application. A revised CV is a new row (new document ID)."""

    __tablename__ = "candidate_documents"
    __table_args__ = (
        CheckConstraint(f"doc_type IN {_in(DOCUMENT_TYPES)}", name="doc_type"),
        CheckConstraint("sha256 ~ '^[a-f0-9]{64}$'", name="sha256"),
        CheckConstraint("size_bytes >= 0", name="size_bytes"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(40), unique=True, default=lambda: new_public_id("doc")
    )
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id"), index=True)
    doc_type: Mapped[str] = mapped_column(String(20), default="cv")
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    original_filename: Mapped[str | None] = mapped_column(String(255))
    content_type: Mapped[str | None] = mapped_column(String(100))
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    storage_key: Mapped[str | None] = mapped_column(String(500))
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class CvProfile(Base):
    """Facts extracted from one CV version (CandidateImport.profile).
    Unique per application + document."""

    __tablename__ = "cv_profiles"
    __table_args__ = (
        UniqueConstraint(
            "application_id", "document_id", name="uq_cv_profiles_application_document"
        ),
        CheckConstraint("schema_version = '1.0'", name="schema_version"),
        CheckConstraint("document_sha256 ~ '^[a-f0-9]{64}$'", name="document_sha256"),
        CheckConstraint(
            "estimated_experience_months IS NULL OR estimated_experience_months >= 0",
            name="experience_months",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(40), unique=True, default=lambda: new_public_id("prof")
    )
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id"), index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("candidate_documents.id"), index=True)
    schema_version: Mapped[str] = mapped_column(String(10), default="1.0")
    document_sha256: Mapped[str] = mapped_column(String(64))
    document_language: Mapped[str] = mapped_column(String(20))
    # Contact as extracted from the CV (restricted). Verified values live on `candidates`.
    contact: Mapped[dict | None] = mapped_column(JSON)
    skills: Mapped[list] = mapped_column(JSON, default=list)
    technologies: Mapped[list] = mapped_column(JSON, default=list)
    certifications: Mapped[list] = mapped_column(JSON, default=list)
    languages: Mapped[list] = mapped_column(JSON, default=list)
    quality_flags: Mapped[list] = mapped_column(JSON, default=list)
    estimated_experience_months: Mapped[int | None] = mapped_column(Integer)
    stated_seniority: Mapped[str | None] = mapped_column(String(100))
    # Hash of the normalized profile: same hash on re-import -> "unchanged", different -> 409.
    payload_hash: Mapped[str] = mapped_column(String(64))
    imported_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    imported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    education: Mapped[list["CvEducation"]] = relationship(
        cascade="all, delete-orphan", order_by="CvEducation.position"
    )
    experiences: Mapped[list["CvExperience"]] = relationship(
        cascade="all, delete-orphan", order_by="CvExperience.position"
    )
    projects: Mapped[list["CvProject"]] = relationship(
        cascade="all, delete-orphan", order_by="CvProject.position"
    )
    skill_evidence: Mapped[list["CvSkillEvidence"]] = relationship(
        cascade="all, delete-orphan", order_by="CvSkillEvidence.position"
    )


class CvEducation(Base):
    __tablename__ = "cv_education"
    __table_args__ = (
        CheckConstraint(
            "graduation_year IS NULL OR graduation_year BETWEEN 1000 AND 9999",
            name="graduation_year",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("cv_profiles.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    qualification: Mapped[str] = mapped_column(String(300))
    institution: Mapped[str | None] = mapped_column(String(300))
    graduation_year: Mapped[int | None] = mapped_column(Integer)


class CvExperience(Base):
    __tablename__ = "cv_experiences"
    __table_args__ = (
        CheckConstraint(f"kind IN {_in(EXPERIENCE_KINDS)}", name="kind"),
        CheckConstraint(f"start_date IS NULL OR start_date ~ {PARTIAL_DATE}", name="start_date"),
        CheckConstraint(
            f"end_date IS NULL OR end_date = 'present' OR end_date ~ {PARTIAL_DATE}",
            name="end_date",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("cv_profiles.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(300))
    organization: Mapped[str | None] = mapped_column(String(300))
    start_date: Mapped[str | None] = mapped_column(String(7))  # YYYY or YYYY-MM
    end_date: Mapped[str | None] = mapped_column(String(7))  # YYYY, YYYY-MM or "present"
    responsibilities: Mapped[list] = mapped_column(JSON, default=list)
    technologies: Mapped[list] = mapped_column(JSON, default=list)


class CvProject(Base):
    __tablename__ = "cv_projects"
    __table_args__ = (CheckConstraint(f"kind IN {_in(PROJECT_KINDS)}", name="kind"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("cv_profiles.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(20))
    description: Mapped[str | None] = mapped_column(Text)
    technologies: Mapped[list] = mapped_column(JSON, default=list)


class CvSkillEvidence(Base):
    """Several entries per skill allowed. chunk_id is local to the document."""

    __tablename__ = "cv_skill_evidence"
    __table_args__ = (
        CheckConstraint(f"evidence_type IN {_in(EVIDENCE_TYPES)}", name="evidence_type"),
        CheckConstraint("page >= 1", name="page"),
        CheckConstraint("confidence IS NULL OR confidence BETWEEN 0 AND 1", name="confidence"),
        CheckConstraint("duration_months IS NULL OR duration_months >= 0", name="duration_months"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("cv_profiles.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    skill: Mapped[str] = mapped_column(String(200), index=True)
    evidence_type: Mapped[str] = mapped_column(String(30))
    page: Mapped[int] = mapped_column(Integer)
    chunk_id: Mapped[str] = mapped_column(String(100))
    quotation: Mapped[str] = mapped_column(Text)
    confidence: Mapped[float | None] = mapped_column(Float)
    duration_months: Mapped[int | None] = mapped_column(Integer)
