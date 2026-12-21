"""Interviews, assessors and reschedule plans. Times are local (Africa/Algiers), without time zone."""

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field

ACTIVE_INTERVIEW_STATUSES = {"proposed", "scheduled"}


class AssessorSeat(BaseModel):
    """One assessor in one interview, with the criteria they evaluate there."""

    assessor_id: str
    criteria: list[str]


class Interview(BaseModel):
    interview_id: str
    recruitment_id: str
    application_id: str
    candidate_label: str          # what the UI shows; no contact details here
    candidate_language: str = "fr"
    start: datetime
    end: datetime
    type: str = "technique"
    assessors: list[AssessorSeat]
    status: str = "scheduled"     # proposed | scheduled | needs_rescheduling | cancelled | completed
    candidate_confirmed: bool = False
    version: int = 1


class Assessor(BaseModel):
    assessor_id: str
    name: str
    skills: list[str]


class Unavailability(BaseModel):
    assessor_id: str
    start: datetime
    end: datetime
    reason: str | None = None


class CandidatePreference(BaseModel):
    application_id: str
    windows: list[tuple[str, str]] = Field(default_factory=list, description="Preferred hours, e.g. [('09:00','12:00')]")
    note: str | None = None


class ChangeKind(str, Enum):
    substitute = "substitute"                        # same slot, another qualified assessor
    new_slot = "new_slot"                            # same assessors, another time
    needs_candidate_input = "needs_candidate_input"  # nothing found: ask the candidate for options


class InterviewSnapshot(BaseModel):
    start: datetime
    end: datetime
    assessor_names: list[str]


class RescheduleChange(BaseModel):
    interview_id: str
    expected_version: int
    application_id: str
    candidate_label: str
    candidate_language: str = "fr"
    candidate_confirmed: bool
    kind: ChangeKind
    withdrawn_assessor_id: str
    substitute_assessor_id: str | None = None
    before: InterviewSnapshot
    after: InterviewSnapshot | None = None
    explanation: str


class ReschedulePlan(BaseModel):
    assessor_id: str
    assessor_name: str
    window_start: datetime
    window_end: datetime
    reason: str
    changes: list[RescheduleChange] = Field(default_factory=list)

    def signature(self) -> list[tuple]:
        """What the plan would do. Two plans with the same signature make the same changes."""
        return sorted(
            (c.interview_id, c.expected_version, c.kind.value, c.substitute_assessor_id,
             c.after.start.isoformat() if c.after else None)
            for c in self.changes
        )


# ---- shortlist scheduling (orchestration) ----

class ShortlistedCandidate(BaseModel):
    """A shortlisted application, reduced to what planning and interview kits need (no contact details)."""

    application_id: str
    candidate_label: str
    language: str = "fr"            # language of the CV: interview questions are written in it
    rank: int = 0
    skills: list[str] = Field(default_factory=list)
    years_experience: int | None = None
    highlights: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)


class InterviewTemplate(BaseModel):
    """How the interviews of a recruitment are run: what is evaluated, for how long."""

    recruitment_id: str
    job_title: str
    criteria: list[str]
    duration_minutes: int = 60
    interview_type: str = "technique"
    max_per_assessor_per_day: int = 3


# ---- applications and evaluation forms (chat actions) ----

APPLICATION_STATUSES = {"new", "in_review", "shortlisted", "rejected"}


class Application(BaseModel):
    """An application as the recruiter sees it in the list (no contact details)."""

    application_id: str
    recruitment_id: str
    candidate_label: str
    candidate_language: str = "fr"
    status: str = "new"           # new | in_review | shortlisted | rejected
    skills: list[str] = Field(default_factory=list)
    version: int = 1


class MissingEvaluation(BaseModel):
    """A finished interview whose evaluation form an assessor has not submitted yet."""

    interview_id: str
    recruitment_id: str
    candidate_label: str
    assessor_id: str
    criteria: list[str]
    ended_at: datetime
