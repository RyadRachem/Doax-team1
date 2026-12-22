from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.models.decision import DECISION_KINDS


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _blank_to_none(v):
    return None if isinstance(v, str) and not v.strip() else v


NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
Justification = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=10, max_length=5000)
]
PublicId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class VersionOnly(Strict):
    version: int = Field(ge=1)


class CloseIn(Strict):
    """HR officially records the decision both sides approved, then closes the recruitment."""

    version: int = Field(ge=1)
    justification: str | None = Field(None, max_length=2000)


class ReasonIn(Strict):
    version: int = Field(ge=1)
    reason: Justification


# ---------------- submitted evaluations ----------------


class ScoreOut(BaseModel):
    skill_id: str
    skill: str
    score: int | None
    observation: str | None


class EvaluationOut(BaseModel):
    id: str
    interview_id: str
    interview_type: str
    interview_starts_at: datetime
    assessor_id: str
    assessor_name: str
    general_assessment: str | None
    recommendation: str | None
    mean_score: Decimal | None
    submitted_at: datetime
    scores: list[ScoreOut]


class InterviewSummary(BaseModel):
    id: str
    type: str
    status: str
    starts_at: datetime


class CandidateEvaluations(BaseModel):
    application_id: str
    candidate_name: str | None
    application_status: str
    interviews: list[InterviewSummary]
    evaluations: list[EvaluationOut]


# ---------------- comparison ----------------


class CriterionOut(BaseModel):
    skill_id: str
    label: str


class GridCriterionOut(BaseModel):
    label: str
    weight: int
    scale_max: int


class AssessorScore(BaseModel):
    assessor_name: str
    score: int | None


class Divergence(BaseModel):
    """A point the DRH should check before deciding. A flag only: never a verdict (D43)."""

    kind: Literal[
        "manager_vs_assessors", "assessors_disagree", "score_spread", "criterion_not_scored"
    ]
    detail: str
    skill_id: str | None = None


class ComparisonRow(BaseModel):
    application_id: str
    candidate_name: str | None
    application_status: str
    evaluations: int
    recommendations: dict[str, int]
    # skill public id -> the score each assessor gave (no aggregate across criteria)
    scores: dict[str, list[AssessorScore]]
    manager_opinion: str | None = None
    divergences: list[Divergence] = []


class ComparisonOut(BaseModel):
    request_id: str
    criteria: list[CriterionOut]
    grid: list[GridCriterionOut]
    grid_version: int | None
    candidates: list[ComparisonRow]


# ---------------- synthesis ----------------


class RecommendationIn(Strict):
    application_id: PublicId
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None

    _blank = field_validator("note", mode="before")(_blank_to_none)


class SynthesisUpdate(Strict):
    version: int = Field(ge=1)
    summary: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20000)] | None = (
        None
    )
    recommendations: list[RecommendationIn] | None = Field(default=None, max_length=50)

    _blank = field_validator("summary", mode="before")(_blank_to_none)


class RecommendationOut(BaseModel):
    application_id: str
    candidate_name: str | None
    note: str | None


class SynthesisOut(BaseModel):
    id: str
    request_id: str
    round: int
    status: str
    summary: str | None
    recommendations: list[RecommendationOut]
    forwarded_at: datetime | None
    version: int
    updated_at: datetime


# ---------------- final decision ----------------


class DecisionCreate(Strict):
    kind: Literal[DECISION_KINDS]  # type: ignore[valid-type]
    application_ids: list[PublicId] = Field(default_factory=list, max_length=50)
    justification: Justification


class DecisionOut(BaseModel):
    id: str
    request_id: str
    kind: str
    application_ids: list[str]
    justification: str
    status: str
    proposed_by: str
    hr_validated_by: str | None = None
    hr_validated_at: datetime | None
    manager_validated_by: str | None = None
    manager_validated_at: datetime | None
    refused_by: str | None = None
    waiting_on: str | None  # "hr" | "manager" while pending
    refusal_reason: str | None
    version: int
    created_at: datetime


class ComplementaryCreate(Strict):
    application_ids: list[PublicId] = Field(min_length=1, max_length=20)
    reason: Justification


class ComplementaryOut(BaseModel):
    id: str
    request_id: str
    application_id: str
    reason: str
    status: str
    created_at: datetime
    returned_at: datetime | None


class RequestStateOut(BaseModel):
    request_id: str
    status: str
    stage: int
    closure_kind: str | None
    closed_reason: str | None
    version: int
