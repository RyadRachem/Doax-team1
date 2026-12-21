from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=10000)]
Ref = Annotated[str, StringConstraints(min_length=1, max_length=40)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SkillRef(BaseModel):
    id: str
    label: str


class MyInterviewOut(BaseModel):
    id: str
    candidate_name: str | None
    job_title: str | None
    type: str
    status: str
    starts_at: datetime
    ends_at: datetime
    location: str
    my_skills: list[SkillRef]
    my_evaluation_status: Literal["none", "draft", "submitted"]


class MyInterviewPage(BaseModel):
    items: list[MyInterviewOut]
    page: int
    page_size: int
    total: int


class CandidateSummary(BaseModel):
    full_name: str | None
    skills: list[str]
    technologies: list[str]
    languages: list[str]
    estimated_experience_months: int | None
    education: list[str]
    experiences: list[str]


class OfferRequirements(BaseModel):
    title: str | None
    responsibilities: str | None
    qualifications: str | None
    work_location: str | None
    required_skills: list[dict]


class PreparationOut(BaseModel):
    interview: MyInterviewOut
    candidate: CandidateSummary | None  # None once the CV access has ended
    cv_available: bool
    cv_url: str | None
    offer: OfferRequirements


class CvOut(BaseModel):
    document_id: str
    original_filename: str | None
    content_type: str | None
    size_bytes: int | None
    uploaded_at: datetime
    profile: dict | None  # extracted CV profile, contact fields excluded


class ScoreIn(Strict):
    skill_id: Ref
    score: Annotated[int, Field(ge=1, le=5)] | None = None
    observation: LongText | None = None


class EvaluationDraftIn(Strict):
    version: int = Field(ge=0)  # 0 when no draft exists yet
    general_assessment: LongText | None = None
    recommendation: Literal["favorable", "reserved", "unfavorable"] | None = None
    scores: list[ScoreIn] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def _unique(self) -> "EvaluationDraftIn":
        if len({s.skill_id for s in self.scores}) != len(self.scores):
            raise ValueError("duplicate_skill")
        return self


class SubmitIn(Strict):
    version: int = Field(ge=1)


class ScoreOut(BaseModel):
    skill_id: str
    skill_label: str
    score: int | None
    observation: str | None


class EvaluationOut(BaseModel):
    id: str | None
    status: Literal["none", "draft", "submitted"]
    general_assessment: str | None
    recommendation: str | None
    score: Decimal | None
    submitted_at: datetime | None
    updated_at: datetime | None
    read_only: bool
    version: int
    scores: list[ScoreOut]  # one entry per skill I assess


class WithdrawIn(Strict):
    reason: NonBlank


class PeriodWithdrawIn(Strict):
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    reason: NonBlank

    @model_validator(mode="after")
    def _period(self) -> "PeriodWithdrawIn":
        if self.ends_at <= self.starts_at:
            raise ValueError("end_before_start")
        return self


class PeriodWithdrawOut(BaseModel):
    withdrawn_interviews: list[str]
    availability_removed: bool


class AvailabilityIn(Strict):
    starts_at: AwareDatetime
    ends_at: AwareDatetime

    @model_validator(mode="after")
    def _period(self) -> "AvailabilityIn":
        if self.ends_at <= self.starts_at:
            raise ValueError("end_before_start")
        return self


class AvailabilityOut(BaseModel):
    id: str
    starts_at: datetime
    ends_at: datetime
    used_by_interviews: int


# ---- calendar, proposals, unavailabilities ----


class CalendarEvent(BaseModel):
    """FullCalendar-compatible event. Datetimes in UTC."""

    id: str
    type: Literal["interview", "unavailability"]
    start: datetime
    end: datetime
    title: str
    status: str | None = None  # interview status
    response: str | None = None  # my answer: pending, accepted, declined


class DeclineIn(Strict):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None


class UnavailabilityIn(Strict):
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = None

    @model_validator(mode="after")
    def _period(self) -> "UnavailabilityIn":
        if self.ends_at <= self.starts_at:
            raise ValueError("end_before_start")
        return self
