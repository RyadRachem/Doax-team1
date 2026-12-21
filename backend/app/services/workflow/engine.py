"""State machines as data. No status or stage is assigned anywhere else.

Each row: (entity, from_status, action, allowed_roles, guard) -> to_status [, stage].
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, forbidden
from app.core.security import utcnow
from app.models import (
    Application,
    Evaluation,
    Interview,
    InterviewAssignment,
    InterviewReminder,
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
    # Cancellation with a reason: the manager withdraws a request not yet approved, HR stops an
    # approved recruitment before its final decision.
    Transition("request", "draft", "cancel", _roles(Role.MANAGER), "closed"),
    Transition("request", "returned", "cancel", _roles(Role.MANAGER), "closed"),
    Transition("request", "submitted", "cancel", _roles(Role.MANAGER), "closed"),
    Transition("request", "approved", "cancel", _roles(Role.HR), "closed"),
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
    # Intake closes, screening starts (the posting stops accepting applications).
    StageTransition(5, "preselection_started", _roles(Role.RECRUITER), 6),
    # Shortlist handed to the internal evaluator.
    StageTransition(6, "preselection_completed", _roles(Role.RECRUITER), 7),
    # Every planned interview is evaluated or cancelled.
    StageTransition(7, "evaluation_completed", _roles(Role.INTERNAL_EVALUATOR), 8),
    StageTransition(8, "synthesis_forwarded", _roles(Role.RECRUITER), 9),
    # HR or the manager asks for another evaluation before deciding.
    StageTransition(9, "complementary_evaluation", _roles(Role.HR, Role.MANAGER), 7),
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
    from app.services.workflow.notifications import on_transition

    on_transition(db, entity, obj, action, actor, reason)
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
        before={"status": old, "version": iv.version - 1},
        after={"status": to, "reason": reason, "version": iv.version},
    )
    sync_reminders(db, iv)


def mark_application_evaluated(db: Session, app: Application, actor_id: int | None) -> None:
    # Only a shortlisted application becomes evaluated; a withdrawn one keeps its status.
    if (app.status, "evaluated") not in APPLICATION_MOVES:
        return
    move_application(db, app, "evaluated", actor_id, audit_action="application_evaluated")


# ---- applications (stages 5, 6, 7 and 9) ----

APPLICATION_MOVES: set[tuple[str, str]] = {
    ("received", "screening"),  # the recruiter sorted it (stage 5)
    ("received", "shortlisted"),  # stage 6 decisions, justification mandatory
    ("screening", "shortlisted"),
    ("received", "rejected"),
    ("screening", "rejected"),
    ("shortlisted", "screening"),  # decision reopened during stage 6
    ("rejected", "screening"),
    ("shortlisted", "evaluated"),  # every assessor submitted (stage 7)
    ("evaluated", "shortlisted"),  # complementary evaluation (stage 9 -> 7)
    ("evaluated", "hired"),  # validated final decision
    ("evaluated", "rejected"),  # not selected by the final decision
    ("shortlisted", "rejected"),
    ("received", "withdrawn"),  # the candidate withdrew
    ("screening", "withdrawn"),
    ("shortlisted", "withdrawn"),
    ("evaluated", "withdrawn"),
}


def move_application(
    db: Session,
    app: Application,
    to: str,
    actor_id: int | None,
    reason: str | None = None,
    *,
    audit_action: str = "application_status_changed",
) -> None:
    old = app.status
    if (old, to) not in APPLICATION_MOVES:
        raise AppError(
            409,
            "invalid_status",
            "This action is not allowed in the current status",
            [{"status": old, "to": to}],
        )
    app.status = to
    app.version += 1
    db.add(
        StatusHistory(
            entity_type="application",
            entity_id=app.id,
            from_status=old,
            to_status=to,
            actor_id=actor_id,
            reason=reason,
        )
    )
    audit.record(
        db,
        actor_id=actor_id,
        action=audit_action,
        entity_type="application",
        entity_id=app.public_id,
        before={"status": old},
        after={"status": to, "reason": reason},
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


# ---- candidate reminders (follow the interview: status, slot and link version) ----

REMINDER_OFFSET = timedelta(hours=24)
REMINDED_STATUSES = ("invited", "confirmed")


def sync_reminders(db: Session, iv: Interview, now=None) -> None:
    """Cancels reminders of an older version of the interview (or of one no longer invited or
    confirmed) and schedules the reminder of the current version 24 h before the start. An
    interview starting in less than 24 h gets no separate reminder."""
    now = now or utcnow()
    live = list(
        db.scalars(
            select(InterviewReminder)
            .where(
                InterviewReminder.interview_id == iv.id,
                InterviewReminder.status == "scheduled",
            )
            .with_for_update()
        )
    )
    wanted = iv.status in REMINDED_STATUSES
    keep = None
    for r in live:
        if wanted and r.interview_link_version == iv.link_version and keep is None:
            keep = r
            continue
        r.status = "cancelled"
        r.cancelled_at = now
        r.cancel_reason = "interview_changed" if wanted else f"interview_{iv.status}"
    db.flush()
    due = iv.starts_at - REMINDER_OFFSET
    if wanted and keep is None and due > now:
        db.add(
            InterviewReminder(
                interview_id=iv.id,
                kind="candidate_24h",
                due_at=due,
                interview_link_version=iv.link_version,
                status="scheduled",
            )
        )
        db.flush()


def mark_reminder(r: InterviewReminder, status: str, at, reason: str | None = None) -> None:
    """scheduled -> sending (claimed) -> sent / failed / unknown; or -> cancelled."""
    allowed = {
        ("scheduled", "sending"),
        ("scheduled", "cancelled"),
        ("sending", "sent"),
        ("sending", "failed"),
        ("sending", "unknown"),
    }
    if (r.status, status) not in allowed:
        raise AppError(409, "invalid_status", "Reminder transition not allowed")
    r.status = status
    if status == "sent":
        r.sent_at = at
    if status == "cancelled":
        r.cancelled_at = at
        r.cancel_reason = reason


# ---- approved candidate messages ----

MESSAGE_MOVES = {
    ("queued", "sent"),
    ("queued", "failed"),
    ("queued", "unknown"),
    ("failed", "queued"),  # retried by a human
    ("unknown", "queued"),  # resent only after a human checked it did not arrive
}


def mark_message(msg, status: str, at, error: str | None = None) -> None:
    if (msg.status, status) not in MESSAGE_MOVES:
        raise AppError(
            409,
            "invalid_status",
            "This message cannot change to that status",
            [{"status": msg.status, "to": status}],
        )
    msg.status = status
    if status == "sent":
        msg.sent_at = at
    if status in ("failed", "unknown"):
        msg.last_error = error


# ---- stages 6, 8 and 9: opinions, syntheses, final decisions, complementary evaluations ----

OPINION_MOVES = {("requested", "given")}
SYNTHESIS_MOVES = {("draft", "forwarded")}
DECISION_MOVES = {
    ("pending", "validated"),  # the second side validated
    ("pending", "refused"),
    ("pending", "superseded"),  # overtaken by a complementary evaluation or a cancellation
}
COMPLEMENTARY_MOVES = {("open", "returned")}


def _move(obj, to: str, allowed: set[tuple[str, str]], code: str = "invalid_status") -> None:
    if (obj.status, to) not in allowed:
        raise AppError(
            409,
            code,
            "This action is not allowed in the current status",
            [{"status": obj.status, "to": to}],
        )
    obj.status = to
    if hasattr(obj, "version"):
        obj.version += 1


def give_opinion(o, opinion: str, comment: str | None, at) -> None:
    _move(o, "given", OPINION_MOVES, "already_answered")
    o.opinion = opinion
    o.comment = comment
    o.given_at = at


def forward_synthesis(s, actor_id: int, at) -> None:
    _move(s, "forwarded", SYNTHESIS_MOVES)
    s.forwarded_by = actor_id
    s.forwarded_at = at


def move_decision(d, to: str) -> None:
    _move(d, to, DECISION_MOVES)


def return_complementary(ce, synthesis_id: int, at) -> None:
    _move(ce, "returned", COMPLEMENTARY_MOVES)
    ce.synthesis_id = synthesis_id
    ce.returned_at = at
