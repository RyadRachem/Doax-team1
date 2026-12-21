from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.models.candidate import CLASSIFICATIONS
from app.models.decision import OPINION_VALUES
from app.modules.gestion_rh.schemas import _clean_email as clean_email


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _s(n: int):
    return Annotated[str, StringConstraints(strip_whitespace=True, max_length=n)]


def _blank_to_none(v):
    return None if isinstance(v, str) and not v.strip() else v


NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
# A justification must say something: at least 10 characters once trimmed.
Justification = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=10, max_length=5000)
]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]
Classification = Literal[CLASSIFICATIONS]  # type: ignore[valid-type]
Opinion = Literal[OPINION_VALUES]  # type: ignore[valid-type]


class VersionOnly(Strict):
    version: int = Field(ge=1)


class ApplicationCreate(Strict):
    """An application received through another channel, registered by the recruiter."""

    full_name: Name
    email: str = Field(max_length=254)
    phone: _s(40) | None = None
    city: _s(120) | None = None
    channel: _s(120) | None = None
    cover_message: _s(5000) | None = None

    _blank = field_validator("phone", "city", "channel", "cover_message", mode="before")(
        _blank_to_none
    )
    _email = field_validator("email")(clean_email)


class ClassifyIn(Strict):
    version: int = Field(ge=1)
    classification: Classification
    note: _s(5000) | None = None

    _blank = field_validator("note", mode="before")(_blank_to_none)


class DecisionIn(Strict):
    version: int = Field(ge=1)
    justification: Justification


class WithdrawIn(Strict):
    version: int = Field(ge=1)
    reason: NonBlank


class OpinionRequestIn(Strict):
    question: NonBlank


class OpinionAnswerIn(Strict):
    opinion: Opinion
    comment: _s(5000) | None = None

    _blank = field_validator("comment", mode="before")(_blank_to_none)


class DocumentOut(BaseModel):
    id: str
    doc_type: str
    original_filename: str | None
    content_type: str | None
    size_bytes: int | None
    sha256: str
    uploaded_at: datetime


class CvSummaryOut(BaseModel):
    id: str
    document_id: str
    document_language: str
    skills: list[str]
    technologies: list[str]
    languages: list[str]
    certifications: list[str]
    estimated_experience_months: int | None
    stated_seniority: str | None
    quality_flags: list[str]
    imported_at: datetime


class OpinionOut(BaseModel):
    id: str
    application_id: str
    candidate_name: str | None
    request_id: str
    question: str
    status: str
    opinion: str | None
    comment: str | None
    requested_at: datetime
    given_at: datetime | None


class EvidenceMatch(BaseModel):
    skill: str
    evidence_type: str
    page: int
    quotation: str


class ApplicationListItem(BaseModel):
    id: str
    candidate_id: str
    candidate_name: str | None
    status: str
    classification: str | None
    source: str
    channel: str | None
    received_at: datetime
    version: int
    # From the latest imported CV profile (None/empty when no CV was imported yet)
    skills: list[str] = []
    estimated_experience_months: int | None = None
    # Passages explaining a search match (skill or text search only)
    matches: list[EvidenceMatch] = []


class ApplicationPage(BaseModel):
    items: list[ApplicationListItem]
    total: int
    page: int
    page_size: int
    counts: dict[str, int]


class ApplicationOut(BaseModel):
    id: str
    request_id: str
    posting_id: str
    candidate_id: str
    full_name: str | None
    email: str | None
    phone: str | None
    city: str | None
    status: str
    classification: str | None
    screening_note: str | None
    decision_reason: str | None
    decided_at: datetime | None
    source: str
    channel: str | None
    cover_message: str | None
    received_at: datetime
    version: int
    documents: list[DocumentOut]
    cv_profile: CvSummaryOut | None
    opinions: list[OpinionOut]


class PublicPostingOut(BaseModel):
    id: str
    title: str | None
    responsibilities: str | None
    work_location: str | None
    qualifications: str | None
    employment_terms: str | None
    required_documents: list[str]


class PublicPostingPage(BaseModel):
    items: list[PublicPostingOut]
    total: int
    page: int
    page_size: int


class PublicApplicationOut(BaseModel):
    reference: str
    status: str
    documents_received: list[str]


class StageOut(BaseModel):
    request_id: str
    status: str
    stage: int
    version: int
