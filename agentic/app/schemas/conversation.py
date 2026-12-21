from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.recruitment import HRBriefing, HRReview, RecruitmentDraft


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
    archived: bool = False
    created_at: str
    updated_at: str


# ---- API payloads ----

class StartConversationIn(BaseModel):
    message: str | None = Field(None, description="Optional first message, e.g. 'Je cherche un développeur'")


class SendMessageIn(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)


class SubmitIn(BaseModel):
    confirm: bool = Field(..., description="Must be true: the manager clicked 'Send to HR'")


class AssistantTurn(BaseModel):
    conversation_id: str
    status: ConversationStatus
    assistant_message: str
    draft: RecruitmentDraft
    missing: list[Gap] = Field(default_factory=list)
    review: HRReview | None = None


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
