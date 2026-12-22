from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.recruitment import HiringReason, HRBriefing, HRReview, RecruitmentDraft


class ConversationStatus(str, Enum):
    collecting = "collecting"            # the assistant is still asking questions
    ready_for_review = "ready_for_review"  # summary shown, waiting for "Send to HR" or corrections
    submitted = "submitted"              # sent to HR, read-only


class Message(BaseModel):
    role: Literal["manager", "user", "assistant"]
    content: str
    created_at: str


class Gap(BaseModel):
    """Something HR needs that the request does not say yet (or says too vaguely)."""

    key: str
    description: str
    required: bool


class ConversationState(BaseModel):
    id: str
    owner_id: str
    title: str = "Nouvelle demande"
    status: ConversationStatus = ConversationStatus.collecting
    language: str = "fr"
    draft: RecruitmentDraft = Field(default_factory=RecruitmentDraft)
    questions_asked: int = 0
    asked_keys: list[str] = Field(default_factory=list)
    vague_points: list[str] = Field(default_factory=list)
    submitted_request_id: str | None = None
    # The backend request created for this conversation (saved draft, or created by a submission that then
    # failed): reused by every later save or submission, so a retry never creates a second request.
    backend_request_id: str | None = None
    archived: bool = False
    created_at: str
    updated_at: str


# ---- API payloads ----

class StartConversationIn(BaseModel):
    message: str | None = Field(None, description="Optional first message, e.g. 'Je cherche un développeur'")


class SendMessageIn(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)


class SubmitCompletions(BaseModel):
    """Values the manager typed in the "Send to HR" dialog for what the conversation left empty."""

    job_title: str | None = Field(None, max_length=200)
    reason: HiringReason | None = None
    start_date: str | None = Field(None, max_length=10)
    location: str | None = Field(None, max_length=200)
    headcount: int | None = Field(None, ge=1, le=10000)
    responsibilities: str | None = Field(None, max_length=10000)
    must_have_skill: str | None = Field(None, max_length=120, description="Skill to send as required (day one)")


class SubmitIn(BaseModel):
    confirm: bool = Field(..., description="Must be true: the manager clicked 'Send to HR'")
    completions: SubmitCompletions | None = None
    draft: RecruitmentDraft | None = Field(None, description="The request as edited in the review form")


class DraftIn(BaseModel):
    draft: RecruitmentDraft


class DraftReview(BaseModel):
    """The edited draft, checked: what the backend would still refuse, and HR warnings."""
    draft: RecruitmentDraft
    blocking: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    can_submit: bool = False
    backend_request_id: str | None = None


class SavedDraftOut(BaseModel):
    request_id: str
    status: str


class AssistantTurn(BaseModel):
    conversation_id: str
    status: ConversationStatus
    assistant_message: str
    draft: RecruitmentDraft
    missing: list[Gap] = Field(default_factory=list)
    review: HRReview | None = None
    # For the "Send to HR" dialog, on every turn: what still blocks sending (in the manager's words), the HR
    # warnings, and whether the request can be sent now.
    blocking: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    can_submit: bool = False


class ConversationOut(BaseModel):
    state: ConversationState
    messages: list[Message]


class ConversationSummary(BaseModel):
    id: str
    title: str
    status: ConversationStatus
    archived: bool
    updated_at: str


class SubmitOut(BaseModel):
    request_id: str
    status: str
    review: HRReview
    briefing: HRBriefing
