"""State machines as data. No status or stage is assigned anywhere else.

Each row: (entity, from_status, action, allowed_roles, guard) -> to_status [, stage].
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.core.errors import AppError, forbidden
from app.core.security import utcnow
from app.models import (
    Application,
    Evaluation,
    Interview,
    InterviewAssignment,
    Role,
    StatusHistory,
    User,
)
from app.services import audit
from app.services.events import StatusChangedEvent, on_status_changed
from app.services.hooks import after_commit

Guard = Callable[[Any, dict], None]


@dataclass(frozen=True)
class Transition:
    entity: str
    from_status: str
    action: str
    roles: frozenset[Role]
    to_status: str
    guard: Guard | None = None
    stage_to: int | None = None


def _roles(*r: Role) -> frozenset[Role]:
    return frozenset(r)


def check_request_complete(obj: Any, ctx: dict) -> None:
    from app.services.workflow.requests import request_missing_items

    missing = request_missing_items(obj)
    if missing:
        from app.services.missing import IncompleteSubmissionError

        raise IncompleteSubmissionError(missing)


REQUEST_TRANSITIONS: list[Transition] = [
    Transition(
        "request",
        "draft",
        "submit",
        _roles(Role.MANAGER),
        "submitted",
        check_request_complete,
        stage_to=2,
    ),
    Transition(
        "request",
        "returned",
        "submit",
        _roles(Role.MANAGER),
        "submitted",
        check_request_complete,
        stage_to=2,
    ),
    Transition("request", "submitted", "approve", _roles(Role.HR), "approved", stage_to=3),
    Transition("request", "submitted", "return", _roles(Role.HR), "returned", stage_to=1),
    Transition("request", "submitted", "reject", _roles(Role.HR), "rejected"),
    Transition("request", "approved", "close", _roles(Role.HR), "closed"),
]


def check_posting_complete(obj: Any, ctx: dict) -> None:
    from app.services.missing import IncompleteSubmissionError
    from app.services.workflow.postings import posting_missing_items

    missing = posting_missing_items(obj)
    if missing:
        raise IncompleteSubmissionError(missing)


def check_strategy_complete(obj: Any, ctx: dict) -> None:
    from app.services.missing import IncompleteSubmissionError
    from app.services.workflow.postings import strategy_missing_items

    missing = strategy_missing_items(obj)
    if missing:
        raise IncompleteSubmissionError(missing)


def _review_cycle(entity: str, author: Role, guard: Guard) -> list[Transition]:
    """draft -> submitted -> approved | returned; returned -> submitted."""
    return [
        Transition(entity, "draft", "submit", _roles(author), "submitted", guard),
        Transition(entity, "returned", "submit", _roles(author), "submitted", guard),
        Transition(entity, "submitted", "approve", _roles(Role.HR), "approved"),
        Transition(entity, "submitted", "return", _roles(Role.HR), "returned"),
    ]


POSTING_TRANSITIONS = _review_cycle("posting", Role.RECRUITER, check_posting_complete)
STRATEGY_TRANSITIONS = _review_cycle("strategy", Role.RECRUITER, check_strategy_complete)

TABLE: list[Transition] = [*REQUEST_TRANSITIONS, *POSTING_TRANSITIONS, *STRATEGY_TRANSITIONS]


@dataclass(frozen=True)
class StageTransition:
    from_stage: int
    action: str
    roles: frozenset[Role]
    to_stage: int


# The request stage moves only through these explicit actions.
STAGE_TABLE: list[StageTransition] = [
    StageTransition(3, "posting_approved", _roles(Role.HR), 4),
    StageTransition(4, "strategy_approved", _roles(Role.HR), 5),
]


def require_stage(req: Any, *stages: int) -> None:
    if req.status != "approved" or req.stage not in stages:
        raise AppError(
            409,
            "wrong_stage",
            "This action is not allowed at the current stage",
            [{"status": req.status, "stage": req.stage, "expected": list(stages)}],
        )


def advance_stage(db: Session, req: Any, action: str, actor: User) -> StageTransition:
    row = next((t for t in STAGE_TABLE if t.action == action and t.from_stage == req.stage), None)
    if row is None or req.status != "approved":
        raise AppError(
            409,
            "wrong_stage",
            "This action is not allowed at the current stage",
            [{"stage": req.stage, "action": action}],
        )
    if actor.role not in row.roles:
        raise forbidden("wrong_role", "Your role cannot perform this action")
    old = req.stage
    req.stage = row.to_stage
    req.version += 1
    db.add(
        StatusHistory(
            entity_type="request_stage",
            entity_id=req.id,
            from_status=str(old),
            to_status=str(row.to_stage),
            actor_id=actor.id,
            reason=action,
        )
    )
    audit.record(
        db,
        actor_id=actor.id,
        action=f"request_stage_{action}",
        entity_type="request",
        entity_id=req.public_id,
        before={"stage": old},
        after={"stage": row.to_stage},
    )
    return row


def apply(
    db: Session,
    entity: str,
    obj: Any,
    action: str,
    actor: User,
    *,
    reason: str | None = None,
    ctx: dict | None = None,
) -> Transition:
    """Role first (403), then status (409), then the guard. Writes status history and audit."""
    candidates = [t for t in TABLE if t.entity == entity and t.action == action]
    if not candidates:
        raise ValueError(f"unknown action {entity}.{action}")
    if not any(actor.role in t.roles for t in candidates):
        raise forbidden("wrong_role", "Your role cannot perform this action")
    transition = next(
        (t for t in candidates if t.from_status == obj.status and actor.role in t.roles), None
    )
    if transition is None:
        raise AppError(
            409,
            "invalid_status",
            "This action is not allowed in the current status",
            [{"status": obj.status, "action": action}],
        )
    if transition.guard:
        transition.guard(obj, ctx or {})

    old = obj.status
    obj.status = transition.to_status
    if transition.stage_to is not None:
        obj.stage = transition.stage_to
    obj.version += 1
    db.add(
        StatusHistory(
            entity_type=entity,
            entity_id=obj.id,
            from_status=old,
            to_status=transition.to_status,
            actor_id=actor.id,
            reason=reason,
        )
    )
    audit.record(
        db,
        actor_id=actor.id,
        action=f"{entity}_{action}",
        entity_type=entity,
        entity_id=obj.public_id,
        before={"status": old},
        after={"status": transition.to_status, "stage": getattr(obj, "stage", None)},
    )
    event = StatusChangedEvent(
        entity_type=entity,
        public_id=obj.public_id,
        old_status=old,
        new_status=transition.to_status,
        actor=actor.public_id,
        timestamp=utcnow(),
    )
    after_commit(db, lambda: on_status_changed(event))
    return transition


# ---- Stage 7: interviews, assessor assignments, evaluations ----
# Some moves are made by the system (candidate confirmation, last evaluation submitted), so the
# actor may be None. Every move writes status history and the audit log.

INTERVIEW_MOVES: set[tuple[str, str]] = {
    ("proposed", "invited"),  # every assessor accepted: the candidate is invited
    ("proposed", "to_reschedule"),  # an assessor declined or withdrew
    ("invited", "confirmed"),  # candidate confirms (the "scheduled" state)
    ("invited", "held"),  # first evaluation submitted
    ("confirmed", "held"),
    ("held", "evaluated"),  # every active assessor submitted
    ("invited", "to_reschedule"),  # an assessor withdrew
    ("confirmed", "to_reschedule"),
    ("to_reschedule", "invited"),  # replanned (new slot, or replaced before confirmation)
    ("to_reschedule", "confirmed"),  # assessor replaced, candidate had confirmed
    ("to_reschedule", "proposed"),  # never invited: the new assessors must accept first
    ("invited", "invited"),  # rescheduled again before confirmation
    ("confirmed", "invited"),  # moved to a new slot: the candidate must confirm again
    ("proposed", "cancelled"),
    ("invited", "cancelled"),
    ("confirmed", "cancelled"),
    ("to_reschedule", "cancelled"),
}


def move_interview(
    db: Session, iv: Interview, to: str, actor_id: int | None, reason: str | None = None
) -> None:
    old = iv.status
    if (old, to) not in INTERVIEW_MOVES:
        raise AppError(
            409,
            "invalid_status",
            "This action is not allowed in the current status",
            [{"status": old, "to": to}],
        )
    iv.status = to
    iv.version += 1
    db.add(
        StatusHistory(
            entity_type="interview",
            entity_id=iv.id,
            from_status=old,
            to_status=to,
            actor_id=actor_id,
            reason=reason,
        )
    )
    audit.record(
        db,
        actor_id=actor_id,
        action="interview_status_changed",
        entity_type="interview",
        entity_id=iv.public_id,
        before={"status": old},
        after={"status": to, "reason": reason},
    )


def mark_application_evaluated(db: Session, app: Application, actor_id: int | None) -> None:
    if app.status == "evaluated":
        return
    old = app.status
    app.status = "evaluated"
    app.version += 1
    db.add(
        StatusHistory(
            entity_type="application",
            entity_id=app.id,
            from_status=old,
            to_status="evaluated",
            actor_id=actor_id,
        )
    )
    audit.record(
        db,
        actor_id=actor_id,
        action="application_evaluated",
        entity_type="application",
        entity_id=app.public_id,
        before={"status": old},
        after={"status": "evaluated"},
    )


def withdraw_interview_assignment(a: InterviewAssignment, reason: str, at) -> None:
    """An assessor leaves an interview. The row is kept as history."""
    a.status = "withdrawn"
    a.withdrawal_reason = reason
    a.withdrawn_at = at


def mark_evaluation_submitted(ev: Evaluation, at) -> None:
    ev.status = "submitted"
    ev.submitted_at = at
    ev.version += 1


# ---- assessor answers to a proposal ----

ASSIGNMENT_RESPONSES: set[tuple[str, str]] = {
    ("pending", "accepted"),
    ("pending", "declined"),
}


def respond_to_assignment(a: InterviewAssignment, response: str, at) -> None:
    """The assessor accepts or declines. A declined row is also withdrawn: it frees the slot."""
    if (a.response, response) not in ASSIGNMENT_RESPONSES:
        raise AppError(
            409,
            "already_responded",
            "You have already answered this proposal",
            [{"response": a.response}],
        )
    a.response = response
    a.responded_at = at
    if response == "declined":
        a.status = "withdrawn"
        a.withdrawal_reason = "declined"
        a.withdrawn_at = at


def resolve_reschedule_request(req, resolution: str, note: str | None, actor_id: int, at) -> None:
    """A candidate's request for another time is closed by the evaluator (open -> resolved)."""
    if req.status != "open":
        raise AppError(409, "already_resolved", "This request was already resolved")
    req.status = "resolved"
    req.resolution = resolution
    req.resolution_note = note
    req.resolved_by = actor_id
    req.resolved_at = at
