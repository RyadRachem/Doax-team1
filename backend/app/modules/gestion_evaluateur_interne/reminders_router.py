"""Candidate reminders (24 h before the interview): inspection and manual cancellation by the
internal evaluator, within his scope. They are scheduled and sent automatically
(scripts/send_due_reminders.py, the `worker` service in docker-compose)."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select

from app.core.errors import not_found
from app.core.security import utcnow
from app.dependencies.auth import get_current_user
from app.dependencies.db import DbSession
from app.dependencies.scope import CurrentScope
from app.models import Interview, InterviewReminder, User
from app.models.evaluation import REMINDER_STATUSES
from app.modules.gestion_evaluateur_interne import repository as repo
from app.services import audit
from app.services.permissions import require_permission
from app.services.workflow.engine import mark_reminder

router = APIRouter(
    prefix="/evaluation/reminders",
    tags=["gestion_evaluateur_interne"],
    dependencies=[Depends(get_current_user)],
)


class ReminderOut(BaseModel):
    id: str
    interview_id: str
    kind: str
    status: str
    due_at: datetime
    sent_at: datetime | None
    cancelled_at: datetime | None
    cancel_reason: str | None


class CancelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)
    ] = Field(default="cancelled_by_evaluator")


def _out(r: InterviewReminder, interview_pid: str) -> ReminderOut:
    return ReminderOut(
        id=r.public_id,
        interview_id=interview_pid,
        kind=r.kind,
        status=r.status,
        due_at=r.due_at,
        sent_at=r.sent_at,
        cancelled_at=r.cancelled_at,
        cancel_reason=r.cancel_reason,
    )


def _scoped(scope):
    sub = repo.visible_interviews(scope).with_only_columns(Interview.id)
    return (
        select(InterviewReminder, Interview.public_id)
        .join(Interview, Interview.id == InterviewReminder.interview_id)
        .where(Interview.id.in_(sub))
    )


@router.get("", response_model=list[ReminderOut])
def list_reminders(
    _: Annotated[User, Depends(require_permission("reminder.read"))],
    scope: CurrentScope,
    db: DbSession,
    status: Literal[REMINDER_STATUSES] | None = None,  # type: ignore[valid-type]
    interview_id: str | None = None,
):
    stmt = _scoped(scope)
    if status:
        stmt = stmt.where(InterviewReminder.status == status)
    if interview_id:
        stmt = stmt.where(Interview.public_id == interview_id)
    rows = db.execute(stmt.order_by(InterviewReminder.due_at).limit(500)).all()
    return [_out(r, pid) for r, pid in rows]


@router.post("/{reminder_id}/cancel", response_model=ReminderOut)
def cancel_reminder(
    reminder_id: str,
    body: CancelIn,
    actor: Annotated[User, Depends(require_permission("reminder.cancel"))],
    scope: CurrentScope,
    db: DbSession,
):
    """Only a scheduled reminder can be cancelled (409 otherwise)."""
    row = db.execute(
        _scoped(scope)
        .where(InterviewReminder.public_id == reminder_id)
        .with_for_update(of=InterviewReminder)
    ).first()
    if row is None:
        raise not_found("Reminder not found")
    r, pid = row
    mark_reminder(r, "cancelled", utcnow(), body.reason)
    db.flush()
    audit.record(
        db,
        actor_id=actor.id,
        action="reminder_cancelled",
        entity_type="reminder",
        entity_id=r.public_id,
        after={"interview": pid, "reason": body.reason},
    )
    return _out(r, pid)
