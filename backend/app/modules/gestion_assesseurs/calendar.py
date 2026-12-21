"""Assessor calendar (a view over interviews and unavailabilities), answers to proposals,
unavailabilities. Interviews outside the assessor's SQL scope are 404."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, conflict, not_found
from app.core.security import utcnow
from app.dependencies.scope import Scope
from app.models import (
    BOOKED_STATUSES,
    HOLDING_RESPONSES,
    Interview,
    InterviewAssignment,
    Unavailability,
    User,
)
from app.modules.gestion_assesseurs import repository as repo
from app.modules.gestion_assesseurs.schemas import CalendarEvent, UnavailabilityIn
from app.modules.gestion_evaluateur_interne import repository as ie_repo
from app.modules.gestion_evaluateur_interne.proposals import check_range
from app.modules.gestion_evaluateur_interne.service import _new_token, send_invitation
from app.services import audit, scheduling
from app.services.notify import notify
from app.services.templates_fr import INTERVIEW_TYPE_FR
from app.services.workflow.engine import move_interview, respond_to_assignment

UNAVAILABLE_TITLE = "Indisponible"


def _scope(me: User) -> Scope:
    return Scope(user_id=me.id, role=me.role)


def _event(iv: Interview, response: str) -> CalendarEvent:
    return CalendarEvent(
        id=iv.public_id,
        type="interview",
        status=iv.status,
        response=response,
        start=iv.starts_at,
        end=iv.ends_at,
        title=INTERVIEW_TYPE_FR.get(iv.type, iv.type),
    )


def calendar(db: Session, me: User, start: datetime, end: datetime) -> list[CalendarEvent]:
    check_range(start, end, "from", "to")
    rows = db.execute(
        select(Interview, InterviewAssignment.response)
        .join(InterviewAssignment, InterviewAssignment.interview_id == Interview.id)
        .where(
            repo.mine(_scope(me)),
            InterviewAssignment.assessor_id == me.id,
            InterviewAssignment.status == "active",
            InterviewAssignment.response.in_(HOLDING_RESPONSES),
            Interview.status.in_(BOOKED_STATUSES),
            Interview.starts_at < end,
            Interview.ends_at > start,
        )
        .order_by(Interview.starts_at, Interview.id)
    ).all()
    events: dict[str, CalendarEvent] = {}
    for iv, response in rows:  # one row per assessed skill: same interview, same answer
        events.setdefault(iv.public_id, _event(iv, response))
    out = list(events.values())
    for u in db.scalars(
        select(Unavailability)
        .where(
            Unavailability.user_id == me.id,
            Unavailability.starts_at < end,
            Unavailability.ends_at > start,
        )
        .order_by(Unavailability.starts_at)
    ):
        out.append(
            CalendarEvent(
                id=u.public_id,
                type="unavailability",
                start=u.starts_at,
                end=u.ends_at,
                title=u.reason or UNAVAILABLE_TITLE,
            )
        )
    return sorted(out, key=lambda e: (e.start, e.id))


# ---- answers to a proposal ----


def _proposal(db: Session, me: User, public_id: str) -> tuple[Interview, list[InterviewAssignment]]:
    """Locks the interview and my active rows. Order of checks: scope (404), then my answer
    (409 already_responded), then the interview status (409 invalid_status)."""
    iv = db.scalar(
        select(Interview)
        .where(Interview.public_id == public_id, repo.mine(_scope(me)))
        .with_for_update(of=Interview)
    )
    if iv is None:
        raise not_found("Interview not found")
    rows = list(
        db.scalars(
            select(InterviewAssignment)
            .where(
                InterviewAssignment.interview_id == iv.id,
                InterviewAssignment.assessor_id == me.id,
                InterviewAssignment.status == "active",
            )
            .order_by(InterviewAssignment.id)
            .with_for_update()
        )
    )
    if any(a.response != "pending" for a in rows):
        raise conflict(
            "already_responded",
            "You have already answered this proposal",
            [{"response": rows[0].response}],
        )
    if iv.status != "proposed":
        raise conflict(
            "invalid_status",
            "This interview is no longer waiting for an answer",
            [{"status": iv.status}],
        )
    if iv.starts_at <= utcnow():
        raise conflict("interview_past", "This interview slot has already passed")
    return iv, rows


def _when(iv: Interview) -> str:
    return f"{iv.starts_at.astimezone(scheduling.business_tz()):%d/%m/%Y à %H:%M}"


def accept(db: Session, me: User, public_id: str) -> CalendarEvent:
    iv, rows = _proposal(db, me, public_id)
    now = utcnow()
    for a in rows:
        respond_to_assignment(a, "accepted", now)
    audit.record(
        db,
        actor_id=me.id,
        action="interview_proposal_accepted",
        entity_type="interview",
        entity_id=iv.public_id,
        before={"response": "pending"},
        after={"response": "accepted", "assignments": [a.public_id for a in rows]},
    )
    db.flush()
    notify(
        db,
        {iv.planned_by},
        "proposal_accepted",
        "interview",
        iv.public_id,
        f"{me.full_name} a accepté l'entretien du {_when(iv)}.",
    )
    waiting = db.scalar(
        select(InterviewAssignment.id)
        .where(
            InterviewAssignment.interview_id == iv.id,
            InterviewAssignment.status == "active",
            InterviewAssignment.response != "accepted",
        )
        .limit(1)
    )
    if waiting is None:
        # Every assessor accepted: invite the candidate (e-mail sent after commit).
        _new_token(iv)  # marks the interview as invited
        move_interview(db, iv, "invited", me.id, "all_assessors_accepted")
        db.flush()
        send_invitation(db, iv)
        notify(
            db,
            {iv.planned_by},
            "interview_invited",
            "interview",
            iv.public_id,
            f"Tous les assesseurs ont accepté l'entretien du {_when(iv)} : candidat invité.",
        )
    db.flush()
    return _event(iv, "accepted")


def decline(db: Session, me: User, public_id: str, reason: str | None) -> CalendarEvent:
    iv, rows = _proposal(db, me, public_id)
    now = utcnow()
    for a in rows:
        respond_to_assignment(a, "declined", now)
    audit.record(
        db,
        actor_id=me.id,
        action="interview_proposal_declined",
        entity_type="interview",
        entity_id=iv.public_id,
        before={"response": "pending"},
        after={
            "response": "declined",
            "reason": reason,
            "assignments": [a.public_id for a in rows],
        },
    )
    move_interview(db, iv, "to_reschedule", me.id, "assessor_declined")
    notify(
        db,
        {iv.planned_by},
        "proposal_declined",
        "interview",
        iv.public_id,
        f"{me.full_name} a refusé l'entretien du {_when(iv)} : à replanifier.",
    )
    db.flush()
    return _event(iv, "declined")


# ---- unavailabilities ----


def add_unavailability(db: Session, me: User, data: UnavailabilityIn) -> CalendarEvent:
    if data.ends_at <= utcnow():
        raise AppError(
            422,
            "validation_error",
            "Invalid request",
            [{"path": "body.ends_at", "code": "in_past"}],
        )
    ie_repo.lock_users(db, {me.id})  # same lock as a proposal on me: no race with a booking
    problems = []
    booked = ie_repo.busy_map(db, {me.id}, data.starts_at, data.ends_at).get(me.id, [])
    if booked:
        problems.append(
            {
                "code": "overlaps_interview",
                "message": "Vous avez un entretien sur cette période : désistez-vous d'abord.",
                "interview_ids": sorted({pid for _, _, pid in booked}),
            }
        )
    if ie_repo.unavailability_map(db, {me.id}, data.starts_at, data.ends_at).get(me.id):
        problems.append(
            {
                "code": "unavailability_overlap",
                "message": "Cette période chevauche une autre indisponibilité.",
            }
        )
    if problems:
        raise conflict(problems[0]["code"], problems[0]["message"], problems)
    u = Unavailability(
        user_id=me.id, starts_at=data.starts_at, ends_at=data.ends_at, reason=data.reason
    )
    db.add(u)
    db.flush()
    audit.record(
        db,
        actor_id=me.id,
        action="unavailability_created",
        entity_type="unavailability",
        entity_id=u.public_id,
        after={"starts_at": u.starts_at.isoformat(), "ends_at": u.ends_at.isoformat()},
    )
    return CalendarEvent(
        id=u.public_id,
        type="unavailability",
        start=u.starts_at,
        end=u.ends_at,
        title=u.reason or UNAVAILABLE_TITLE,
    )


def delete_unavailability(db: Session, me: User, public_id: str) -> None:
    u = db.scalar(
        select(Unavailability)
        .where(Unavailability.public_id == public_id, Unavailability.user_id == me.id)
        .with_for_update()
    )
    if u is None:
        raise not_found("Unavailability not found")
    audit.record(
        db,
        actor_id=me.id,
        action="unavailability_deleted",
        entity_type="unavailability",
        entity_id=u.public_id,
        before={"starts_at": u.starts_at.isoformat(), "ends_at": u.ends_at.isoformat()},
    )
    db.delete(u)
    db.flush()
