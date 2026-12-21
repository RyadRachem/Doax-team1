"""Pending actions: what the assistant prepared, waiting for the user's click.

Lifecycle:
    draft ──(all required info collected)──► awaiting_confirmation ──(click Confirm)──► executing ──► executed
      │                                         │  │  │                                     └──────► failed
      │                                         │  │  └─(newer proposal of the same kind)──► superseded
      │                                         │  └─(time out)──────────────────────────► expired
      │                                         └─(click Cancel)───────────────────────────► cancelled
      └─ confirm finds the data changed ─► stale (must be prepared again)
"""

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class ActionStatus(str, Enum):
    draft = "draft"
    awaiting_confirmation = "awaiting_confirmation"
    executing = "executing"
    executed = "executed"
    failed = "failed"
    cancelled = "cancelled"
    expired = "expired"
    superseded = "superseded"
    stale = "stale"


OPEN_STATUSES = {ActionStatus.draft, ActionStatus.awaiting_confirmation}


# ---- Cards: what the frontend renders in the chat ----

class CardRow(BaseModel):
    label: str
    before: str | None = None
    after: str | None = None
    kind: str | None = None   # e.g. substitute | new_slot | needs_candidate_input
    note: str | None = None


class PendingActionCard(BaseModel):
    type: Literal["pending_action"] = "pending_action"
    action_id: str
    action_type: str
    title: str
    summary: str
    rows: list[CardRow] = Field(default_factory=list)
    effects: list[str] = Field(default_factory=list, description="What will happen on Confirm")
    warnings: list[str] = Field(default_factory=list)
    trace: list[str] = Field(default_factory=list, description="Steps the agent went through (orchestration)")
    details_url: str | None = None
    status: ActionStatus
    expires_at: str | None = None
    preview_only: bool = False
    confirm_url: str
    cancel_url: str


class ActionResultCard(BaseModel):
    type: Literal["action_result"] = "action_result"
    action_id: str
    action_type: str
    status: ActionStatus
    title: str
    message: str
    details: list[str] = Field(default_factory=list)
    details_url: str | None = None


Card = PendingActionCard | ActionResultCard


class PendingAction(BaseModel):
    id: str
    conversation_id: str
    owner_id: str
    owner_role: str
    action_type: str
    status: ActionStatus
    params: dict = Field(default_factory=dict, description="Information collected so far (slot filling)")
    missing: list[str] = Field(default_factory=list)
    preview: dict | None = Field(None, description="Exactly what will be executed, as prepared")
    card: PendingActionCard | None = None
    result: dict | None = None
    error: str | None = None
    created_at: str
    updated_at: str
    expires_at: str | None = None
    executed_at: str | None = None


class ActionOutcome(BaseModel):
    """Answer of the confirm / cancel routes. HTTP 200 for every known outcome: `status` says what happened."""

    action_id: str
    status: ActionStatus
    message: str
    card: Card
