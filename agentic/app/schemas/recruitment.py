"""Hiring request: the structured output the manager sends to HR."""

from enum import Enum

from pydantic import BaseModel, Field


class SkillCategory(str, Enum):
    must_have = "must_have"        # required on day one
    learnable = "learnable"        # can be learned after hiring
    nice_to_have = "nice_to_have"  # a plus, never a reason to reject


class Urgency(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"


class HiringReason(str, Enum):
    departure = "departure"
    new_position = "new_position"
    workload = "workload"
    new_initiative = "new_initiative"


class SkillRequirement(BaseModel):
    name: str
    category: SkillCategory | None = None  # None = the manager has not said yet
    reason: str | None = Field(None, description="Why it is in this category, in a few words")


class RecruitmentDraft(BaseModel):
    """Every field is optional while the conversation is going on."""

    job_title: str | None = None
    department: str | None = None
    headcount: int | None = Field(None, ge=1)
    location: str | None = None
    start_date: str | None = Field(None, description="ISO date or plain text such as 'février 2027'")
    urgency: Urgency | None = None
    reason: HiringReason | None = None
    responsibilities: list[str] = Field(default_factory=list)
    skills: list[SkillRequirement] = Field(default_factory=list)
    experience: str | None = Field(None, description="As the manager said it, e.g. '2 ans minimum'")
    team_context: str | None = None
    mentoring_available: bool | None = None
    # Filled by the manager in the structured review form (never invented by the assistant).
    justification: str | None = Field(None, max_length=5000, description="Why the hire is needed, in detail")
    languages: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    additional_info: str | None = Field(None, max_length=5000)

    def must_haves(self) -> list[SkillRequirement]:
        return [s for s in self.skills if s.category == SkillCategory.must_have]


class HRReview(BaseModel):
    """Plain-code checks shown to HR. Never a hire / reject recommendation."""

    complete: bool
    missing: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    summary: str = ""


# ---- Research done when the request reaches HR ----

class SimilarRequest(BaseModel):
    request_id: str
    job_title: str
    department: str | None = None
    status: str
    created_at: str
    similarity: float


class PastOutcome(BaseModel):
    recruitment_id: str
    job_title: str
    filled: bool
    days_to_fill: int | None = None


class MatchingCVs(BaseModel):
    count: int
    must_haves_used: list[str]
    examples: list[str] = Field(default_factory=list, description="Candidate references, never personal data")


class HRBriefing(BaseModel):
    similar_requests: list[SimilarRequest] = Field(default_factory=list)
    open_duplicates: list[SimilarRequest] = Field(default_factory=list)
    matching_cvs: MatchingCVs | None = None
    past_outcomes: list[PastOutcome] = Field(default_factory=list)
    highlights: list[str] = Field(default_factory=list, description="One-line facts for the HR screen")


class SubmittedRequest(BaseModel):
    """What the backend stores and HR receives."""

    request_id: str
    manager_id: str
    conversation_id: str
    draft: RecruitmentDraft
    review: HRReview
    briefing: HRBriefing
    status: str = "submitted"
    submitted_at: str
