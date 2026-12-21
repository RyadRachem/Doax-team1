"""Proposed v1 exchange format. No backend or model calls."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Text = Annotated[str, StringConstraints(min_length=1, pattern=r"\S")]
YearMonth = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}(-(0[1-9]|1[0-2]))?$")]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class Contact(Record):
    """For authorized backend profile storage only."""

    full_name: Text | None = None
    email: Text | None = None
    phone: Text | None = None
    city: Text | None = None


class Education(Record):
    qualification: Text
    institution: Text | None = None
    graduation_year: int | None = Field(default=None, ge=1000, le=9999)


class Experience(Record):
    kind: Literal["employment", "internship", "freelance", "unknown"]
    title: Text
    organization: Text | None = None
    start: YearMonth | None = None
    end: YearMonth | Literal["present"] | None = None
    responsibilities: list[Text] = Field(default_factory=list)
    technologies: list[Text] = Field(default_factory=list)


class Project(Record):
    name: Text
    kind: Literal["professional", "academic", "personal", "unknown"]
    description: Text | None = None
    technologies: list[Text] = Field(default_factory=list)


EvidenceType = Literal["professional_project", "academic_project", "training_only", "mentioned_only"]


class SkillEvidence(Record):
    skill: Text
    evidence_type: EvidenceType
    page: int = Field(ge=1)
    chunk_id: Text
    quotation: Text
    confidence: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    duration_months: int | None = Field(default=None, ge=0)


class CandidateProfile(Record):
    """Facts extracted from one version of one CV, before linking it to a job."""

    contact: Contact | None = Field(default=None, repr=False)
    education: list[Education] = Field(default_factory=list)
    experiences: list[Experience] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    skills: list[Text] = Field(default_factory=list)
    technologies: list[Text] = Field(default_factory=list)
    skill_evidence: list[SkillEvidence] = Field(default_factory=list, repr=False)
    certifications: list[Text] = Field(default_factory=list)
    languages: list[Text] = Field(default_factory=list)
    estimated_experience_months: int | None = Field(default=None, ge=0)
    stated_seniority: Text | None = None
    quality_flags: list[Literal["partial_extraction", "ambiguous_dates",
                                "unknown_language", "needs_ocr",
                                "unverified_evidence"]] = Field(default_factory=list)

    def verify_quotes(self, raw_pages: list[str]) -> None:
        """Check against original page text before export, never against a summary."""
        for item in self.skill_evidence:
            if item.page > len(raw_pages) or item.quotation not in raw_pages[item.page - 1]:
                raise ValueError("Evidence does not match its source page")


class CandidateImport(Record):
    schema_version: Literal["1.0"]
    application_id: Text
    document_id: Text
    document_sha256: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
    document_language: Text
    profile: CandidateProfile = Field(repr=False)


class ImportReceipt(Record):
    status: Literal["imported", "unchanged"]
    candidate_id: Text
    application_id: Text
    document_id: Text
    job_id: Text
