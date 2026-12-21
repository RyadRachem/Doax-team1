"""Candidate side of the signed links, and the evaluator's view of reschedule requests.

GET on a link only reads. The candidate's POST confirms or stores a request; a request never
changes the interview: the evaluator (or the agent on his behalf) decides and resolves it.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import conflict, not_found
from app.core.security import utcnow
from app.dependencies.scope import Scope
from app.models import Application, Candidate, Interview, RescheduleRequest, User
from app.modules.gestion_evaluateur_interne import repository as repo
from app.modules.gestion_evaluateur_interne.schemas import (
    CandidateRef,
    ChangeRequestAck,
    ChangeRequestIn,
    LinkViewOut,
    RescheduleRequestOut,
    RescheduleResolveIn,
)
from app.services import audit, language, links, scheduling
from app.services.notify import notify
from app.services.workflow.engine import move_interview, resolve_reschedule_request

CONFIRMABLE = ("invited", "confirmed")
CHANGEABLE = ("invited", "confirmed")


# ---- candidate (public, signed link) ----


def view(db: Session, token: str) -> LinkViewOut:
    """Read only: e-mail scanners open links, so nothing may change here."""
    payload = links.verify(token)
    iv, app = links.resolve(db, token, payload["purpose"])
    future = iv.starts_at > utcnow()
    lang = language.email_language(language.cv_languages(db, [app.id])[app.id])
    return LinkViewOut(
        purpose=payload["purpose"],
        language=lang,
        status=iv.status,
        type=iv.type,
        starts_at=iv.starts_at,
        ends_at=iv.ends_at,
        location=iv.location,
        preparation=iv.preparation,
        already_confirmed=iv.status == "confirmed",
        can_confirm=payload["purpose"] == "confirm" and future and iv.status == "invited",
        can_request_change=payload["purpose"] == "request" and future and iv.status in CHANGEABLE,
    )


def confirm(db: Session, token: str) -> Interview:
    iv, _ = links.resolve(db, token, "confirm", lock=True)
    if iv.status == "confirmed":
        return iv  # pressing twice is harmless
    if iv.status != "invited":
        raise conflict("not_confirmable", "This interview cannot be confirmed any more")
    if iv.starts_at <= utcnow():
        raise conflict("interview_past", "This interview has already taken place")
    iv.confirmed_at = utcnow()
    move_interview(db, iv, "confirmed", None, "candidate_confirmed_by_link")
    db.flush()
    return iv


def request_change(db: Session, token: str, data: ChangeRequestIn) -> ChangeRequestAck:
    iv, _ = links.resolve(db, token, "request", lock=True)
    if iv.status not in CHANGEABLE or iv.starts_at <= utcnow():
        raise conflict("not_changeable", "A new time can no longer be requested for this interview")
    req = RescheduleRequest(
        interview_id=iv.id,
        interview_link_version=iv.link_version,
        message=data.message,
        preferred_slots=[s.model_dump(mode="json") for s in data.preferred_slots],
        status="open",
    )
    db.add(req)
    db.flush()
    audit.record(
        db,
        actor_id=None,
        action="reschedule_requested",
        entity_type="interview",
        entity_id=iv.public_id,
        after={"request": req.public_id, "preferred_slots": len(data.preferred_slots)},
    )
    local = iv.starts_at.astimezone(scheduling.business_tz())
    notify(
        db,
        {iv.planned_by},
        "reschedule_requested",
        "reschedule_request",
        req.public_id,
        f"Le candidat demande un autre horaire pour l'entretien du {local:%d/%m/%Y à %H:%M}.",
    )
    db.refresh(req)
    return ChangeRequestAck(id=req.public_id, status=req.status, created_at=req.created_at)


# ---- evaluator ----


def _visible(scope: Scope):
    """Requests on interviews in the evaluator's scope (SQL)."""
    ivs = repo.visible_interviews(scope).with_only_columns(Interview.id).subquery()
    return (
        select(RescheduleRequest, Interview, Application, Candidate)
        .join(Interview, Interview.id == RescheduleRequest.interview_id)
        .join(Application, Application.id == Interview.application_id)
        .join(Candidate, Candidate.id == Application.candidate_id)
        .where(Interview.id.in_(select(ivs.c.id)))
    )


def _out(db: Session, req, iv, app, cand) -> RescheduleRequestOut:
    resolver = db.get(User, req.resolved_by) if req.resolved_by else None
    cv_lang = language.cv_languages(db, [app.id])[app.id]
    return RescheduleRequestOut(
        id=req.public_id,
        interview_id=iv.public_id,
        application_id=app.public_id,
        candidate=CandidateRef(id=cand.public_id, full_name=cand.full_name),
        cv_language=cv_lang,
        email_language=language.email_language(cv_lang),
        interview_status=iv.status,
        interview_starts_at=iv.starts_at,
        interview_ends_at=iv.ends_at,
        message=req.message,
        preferred_slots=list(req.preferred_slots or []),
        status=req.status,
        resolution=req.resolution,
        resolution_note=req.resolution_note,
        resolved_by=resolver.public_id if resolver else None,
        resolved_at=req.resolved_at,
        created_at=req.created_at,
    )


def list_requests(db: Session, scope: Scope, status: str) -> list[RescheduleRequestOut]:
    stmt = _visible(scope)
    if status != "all":
        stmt = stmt.where(RescheduleRequest.status == status)
    rows = db.execute(
        stmt.order_by(RescheduleRequest.created_at, RescheduleRequest.id).limit(200)
    ).all()
    return [_out(db, *r) for r in rows]


def _one(db: Session, scope: Scope, public_id: str, lock: bool = False):
    stmt = _visible(scope).where(RescheduleRequest.public_id == public_id)
    if lock:
        stmt = stmt.with_for_update(of=RescheduleRequest)
    row = db.execute(stmt).first()
    if row is None:
        raise not_found("Reschedule request not found")
    return row


def get_request(db: Session, scope: Scope, public_id: str) -> RescheduleRequestOut:
    return _out(db, *_one(db, scope, public_id))


def resolve(
    db: Session, scope: Scope, actor: User, public_id: str, data: RescheduleResolveIn
) -> RescheduleRequestOut:
    req, iv, app, cand = _one(db, scope, public_id, lock=True)
    if req.status == "resolved":
        raise conflict("already_resolved", "This request was already resolved")
    resolve_reschedule_request(req, data.resolution, data.note, actor.id, utcnow())
    audit.record(
        db,
        actor_id=actor.id,
        action="reschedule_request_resolved",
        entity_type="reschedule_request",
        entity_id=req.public_id,
        before={"status": "open"},
        after={"status": "resolved", "resolution": data.resolution, "interview": iv.public_id},
    )
    db.flush()
    return _out(db, req, iv, app, cand)
