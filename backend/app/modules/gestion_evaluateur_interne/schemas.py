from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Location = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Ref = Annotated[str, StringConstraints(min_length=1, max_length=40)]
InterviewType = Literal["hr", "technical", "situational", "manager"]
Duration = Annotated[int, Field(ge=15, le=480)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Page(BaseModel):
    page: int
    page_size: int
    total: int


# ---- skills and assessors ----


class SkillOut(BaseModel):
    id: str
    label: str


class SkillCreate(Strict):
    label: Label


class AssessorSkillIn(Strict):
    skill_id: Ref
    level: Annotated[int, Field(ge=1, le=5)]


class AssessorSkillsUpdate(Strict):
    skills: list[AssessorSkillIn] = Field(max_length=50)

    @field_validator("skills")
    @classmethod
    def _unique(cls, v: list[AssessorSkillIn]) -> list[AssessorSkillIn]:
        if len({s.skill_id for s in v}) != len(v):
            raise ValueError("duplicate_skill")
        return v


class AssessorSkillOut(BaseModel):
    skill_id: str
    label: str
    level: int


class SlotOut(BaseModel):
    starts_at: datetime
    ends_at: datetime


class AvailabilityOut(SlotOut):
    id: str


class AssessorOut(BaseModel):
    id: str
    full_name: str
    skills: list[AssessorSkillOut]
    availabilities: list[AvailabilityOut]  # upcoming, next 14 days
    interviews_this_week: int
    upcoming_interviews: int


class AssessorPage(Page):
    items: list[AssessorOut]


# ---- suggestions, slots, conflicts ----


class SuggestionIn(Strict):
    skill_id: Ref
    starts_at: AwareDatetime
    duration_minutes: Duration
    interview_id: Ref | None = None  # when replanning: ignore this interview's own booking


class SuggestionOut(BaseModel):
    assessor_id: str
    full_name: str
    level: int | None
    interviews_this_week: int
    eligible: bool
    reasons: list[str]


class SuggestionsOut(BaseModel):
    skill_id: str
    starts_at: datetime
    ends_at: datetime
    suggestions: list[SuggestionOut]  # eligible, ranked
    excluded: list[SuggestionOut]


class SlotsIn(Strict):
    assessor_ids: list[Ref] = Field(min_length=1, max_length=10)
    duration_minutes: Duration
    application_id: Ref | None = None
    interview_id: Ref | None = None
    from_time: AwareDatetime | None = None
    limit: Annotated[int, Field(ge=1, le=50)] = 10


class AssignmentIn(Strict):
    skill_id: Ref
    assessor_id: Ref


def _unique_skills(v: list[AssignmentIn]) -> list[AssignmentIn]:
    if len({a.skill_id for a in v}) != len(v):
        raise ValueError("duplicate_skill")
    return v


class InterviewPlan(Strict):
    type: InterviewType
    duration_minutes: Duration
    location: Location
    starts_at: AwareDatetime
    assignments: list[AssignmentIn] = Field(min_length=1, max_length=10)

    _skills = field_validator("assignments")(_unique_skills)


class ConflictOut(BaseModel):
    code: str
    message: str
    skill_id: str | None = None
    assessor_id: str | None = None
    interview_id: str | None = None


class CheckOut(BaseModel):
    ok: bool
    conflicts: list[ConflictOut]


# ---- interviews ----


class InterviewAssessorOut(BaseModel):
    assignment_id: str
    skill_id: str
    skill_label: str
    assessor_id: str
    assessor_name: str
    assessor_role: str = "assessor"
    status: str
    response: str
    withdrawal_reason: str | None
    withdrawn_at: datetime | None


class CandidateRef(BaseModel):
    id: str
    full_name: str | None


class InterviewOut(BaseModel):
    id: str
    application_id: str
    candidate: CandidateRef
    cv_language: str | None = None
    email_language: Literal["fr", "en"] = "fr"
    request_id: str
    job_title: str | None
    type: str
    status: str
    starts_at: datetime
    ends_at: datetime
    duration_minutes: int
    location: str
    preparation: str | None = None
    confirmed_at: datetime | None
    assessors: list[InterviewAssessorOut]
    evaluations_submitted: int
    evaluations_expected: int
    version: int


class InterviewPage(Page):
    items: list[InterviewOut]


class InterviewUpdate(Strict):
    version: int = Field(ge=1)
    type: InterviewType | None = None
    location: Location | None = None


class InterviewCancel(Strict):
    version: int = Field(ge=1)
    reason: NonBlank


class RemindOut(BaseModel):
    reminded: int


# ---- dashboard ----


class ApplicationOut(BaseModel):
    id: str
    candidate: CandidateRef
    cv_language: str | None = None
    email_language: Literal["fr", "en"] = "fr"
    request_id: str
    job_title: str | None
    status: str


class PendingEvaluationOut(BaseModel):
    interview: InterviewOut
    submitted: int
    expected: int
    missing_assessors: list[CandidateRef]


class DashboardOut(BaseModel):
    to_schedule: list[ApplicationOut]
    to_reschedule: list[InterviewOut]
    pending_evaluations: list[PendingEvaluationOut]


# ---- replanning ----


class VacancyOut(BaseModel):
    skill_id: str
    skill_label: str
    withdrawn_assessor: CandidateRef | None
    withdrawal_reason: str | None
    suggestions: list[SuggestionOut]  # eligible on the same slot, ranked


class ReplanItemOut(BaseModel):
    interview: InterviewOut
    vacancies: list[VacancyOut]


class ReplanChange(Strict):
    interview_id: Ref
    version: int = Field(ge=1)
    option: Literal["replace", "reschedule"]
    starts_at: AwareDatetime | None = None  # required for "reschedule"
    assignments: list[AssignmentIn] = Field(default_factory=list, max_length=10)

    _skills = field_validator("assignments")(_unique_skills)

    @model_validator(mode="after")
    def _slot_for_reschedule(self) -> "ReplanChange":
        if self.option == "reschedule" and self.starts_at is None:
            raise ValueError("starts_at_required_for_reschedule")
        if self.option == "replace" and self.starts_at is not None:
            raise ValueError("replace_keeps_the_slot")
        return self


class ApprovalMetadata(Strict):
    """Proof of human approval from the AI assistant's PENDING ACTION card."""

    pending_action_id: Annotated[
        str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9._:-]{1,100}$")
    ]
    approved_by: Ref
    approved_at: AwareDatetime
    content_sha256: Annotated[
        str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Fa-f0-9]{64}$")
    ]


MessageKind = Literal["replanning", "clarification", "availability_request"]


class ApprovedMessageIn(Strict):
    candidate_id: Ref
    interview_ids: list[Ref] = Field(min_length=1, max_length=20)
    kind: MessageKind = "replanning"
    language: Literal["fr", "en"] | None = None
    subject: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    body: Annotated[str, StringConstraints(min_length=1, max_length=10000)]

    @field_validator("interview_ids")
    @classmethod
    def _unique_interviews(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("duplicate_interview")
        return v


class CandidateMessageBatchIn(Strict):
    """Standalone approved emails (clarification or availability request, no slot change)."""

    approval: ApprovalMetadata
    messages: list[ApprovedMessageIn] = Field(min_length=1, max_length=50)


class CandidateMessageOut(BaseModel):
    id: str
    operation_key: str
    kind: str
    candidate_id: str
    interview_ids: list[str]
    language: str
    subject: str
    content_sha256: str
    approved_by: str
    approved_at: datetime
    ai_assisted: bool
    status: str
    attempts: int
    last_error: str | None
    sent_at: datetime | None
    created_at: datetime


class CandidateMessageRetryIn(Strict):
    # Required when retrying an `unknown` SMTP outcome (human confirms it did not arrive).
    confirm_unknown_resend: bool = False


class ReplanApplyIn(Strict):
    changes: list[ReplanChange] = Field(min_length=1, max_length=50)
    dry_run: bool = False
    approval: ApprovalMetadata | None = None
    messages: list[ApprovedMessageIn] = Field(default_factory=list, max_length=50)

    @field_validator("changes")
    @classmethod
    def _unique(cls, v: list[ReplanChange]) -> list[ReplanChange]:
        if len({c.interview_id for c in v}) != len(v):
            raise ValueError("duplicate_interview")
        return v

    @model_validator(mode="after")
    def _approval_matches_messages(self) -> "ReplanApplyIn":
        if not self.dry_run and ((self.approval is None) != (len(self.messages) == 0)):
            raise ValueError("approval_and_messages_must_be_sent_together")
        return self


class ReplanSide(BaseModel):
    status: str
    starts_at: datetime
    ends_at: datetime
    assessors: list[InterviewAssessorOut]


class ReplanResultItem(BaseModel):
    interview_id: str
    candidate_id: str | None = None
    cv_language: str | None = None
    email_language: Literal["fr", "en"] | None = None
    option: str
    before: ReplanSide
    after: ReplanSide
    candidate_notified: bool


class ReplanApplyOut(BaseModel):
    applied: bool
    items: list[ReplanResultItem]
    emails_queued: int
    messages: list[CandidateMessageOut] = Field(default_factory=list)


class ConfirmOut(BaseModel):
    status: str
    starts_at: datetime
    ends_at: datetime
    location: str


# ---- calendar and proposals (/evaluator) ----


class BusyBlockOut(BaseModel):
    """What the evaluator sees of an assessor's calendar: time and status, nothing else."""

    start: datetime
    end: datetime
    status: str  # an interview status, or "unavailable"


class SkillRefOut(BaseModel):
    id: str
    label: str


class AvailableAssessorOut(BaseModel):
    id: str
    full_name: str
    matched_skills: list[SkillRefOut]
    matches: int


class ProposalAssessorIn(Strict):
    assessor_id: Ref
    skill_id: Ref


Preparation = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]


class InterviewProposalIn(Strict):
    application_id: Ref
    type: InterviewType
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    place_or_link: Location
    preparation: Preparation | None = None
    assessors: list[ProposalAssessorIn] = Field(min_length=1, max_length=10)

    @field_validator("assessors")
    @classmethod
    def _one_assessor_per_skill(cls, v: list[ProposalAssessorIn]) -> list[ProposalAssessorIn]:
        if len({a.skill_id for a in v}) != len(v):
            raise ValueError("duplicate_skill")
        return v

    @model_validator(mode="after")
    def _period(self) -> "InterviewProposalIn":
        if self.ends_at <= self.starts_at:
            raise ValueError("end_before_start")
        minutes = (self.ends_at - self.starts_at).total_seconds() / 60
        if not 15 <= minutes <= 480:
            raise ValueError("duration_out_of_range")
        return self


# ---- candidate links and reschedule requests ----


class LinkViewOut(BaseModel):
    """What the candidate sees when opening a link. Opening changes nothing."""

    purpose: Literal["confirm", "request"]
    language: Literal["fr", "en"]
    status: str
    type: str
    starts_at: datetime
    ends_at: datetime
    location: str
    preparation: str | None
    already_confirmed: bool
    can_confirm: bool
    can_request_change: bool


class PreferredSlot(Strict):
    starts_at: AwareDatetime
    ends_at: AwareDatetime

    @model_validator(mode="after")
    def _period(self) -> "PreferredSlot":
        if self.ends_at <= self.starts_at:
            raise ValueError("end_before_start")
        return self


class ChangeRequestIn(Strict):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    preferred_slots: list[PreferredSlot] = Field(default_factory=list, max_length=5)


class ChangeRequestAck(BaseModel):
    id: str
    status: str
    created_at: datetime


class RescheduleRequestOut(BaseModel):
    id: str
    interview_id: str
    application_id: str
    candidate: CandidateRef
    cv_language: str | None = None
    email_language: Literal["fr", "en"] = "fr"
    interview_status: str
    interview_starts_at: datetime
    interview_ends_at: datetime
    message: str
    preferred_slots: list[dict]
    status: str
    resolution: str | None
    resolution_note: str | None
    resolved_by: str | None
    resolved_at: datetime | None
    created_at: datetime


class RescheduleResolveIn(Strict):
    resolution: Literal["rescheduled", "kept", "cancelled", "other"]
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None
