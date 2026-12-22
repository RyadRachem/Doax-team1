from sqlalchemy.orm import Session

from app.core.errors import AppError, conflict, not_found
from app.core.text import normalize_name
from app.dependencies.scope import Scope
from app.models import (
    RecruitmentRequest,
    Role,
    RequestComment,
    RequestPosition,
    RequestSkill,
    RequestVersion,
    StatusHistory,
    User,
)
from app.modules.gestion_manager import repository as repo
from app.modules.gestion_manager.schemas import (
    ChecklistStep,
    CommentIn,
    HistoryEntry,
    RequestCreate,
    RequestFields,
    RequestUpdate,
    Tracking,
)
from app.services import audit
from app.services.notify import active_role_ids, notify
from app.services.email import notify_missing
from app.services.missing import IncompleteSubmissionError
from app.services.workflow import engine
from app.services.workflow.requests import request_snapshot

EDITABLE = ("draft", "returned")

STEPS = [
    ("need", "Expression du besoin"),
    ("hr_review", "Examen par les RH"),
    ("posting", "Offre d'emploi"),
    ("strategy", "Stratégie de recherche"),
    ("applications", "Réception des candidatures"),
    ("screening", "Présélection"),
    ("evaluation", "Évaluation"),
    ("summary", "Synthèse"),
    ("decision", "Décision finale"),
]
STAGE_ACTOR = {
    1: "manager",
    2: "hr",
    3: "recruiter",
    4: "recruiter",
    5: "recruiter",
    6: "recruiter",
    7: "internal_evaluator",
    8: "recruiter",
    9: "hr",
}


def get_request(
    db: Session, scope: Scope, public_id: str, lock: bool = False
) -> RecruitmentRequest:
    req = repo.get_visible(db, scope, public_id, lock=lock)
    if req is None:
        raise not_found("Request not found")  # same answer for "missing" and "not yours"
    return req


def check_version(obj, version: int) -> None:
    if obj.version != version:
        raise conflict("stale_version", "The resource was modified by someone else")


def _apply_fields(req: RecruitmentRequest, data: RequestFields) -> None:
    given = data.model_fields_set
    for name in (
        "title",
        "reason",
        "reason_details",
        "start_date",
        "responsibilities",
        "department",
        "experience",
        "additional_info",
    ):
        if name in given:
            setattr(req, name, getattr(data, name))
    for name in ("languages", "tools"):
        if name in given:
            setattr(req, name, getattr(data, name) or [])
    if "positions" in given:
        req.positions = [
            RequestPosition(location=p.location, count=p.count) for p in data.positions or []
        ]
    if "skills" in given:
        # Update a skill kept under the same name in place: replacing it by a new row would insert the
        # new one before deleting the old one and break the (request, name) unique constraint.
        current = {s.name_norm: s for s in req.skills}
        rows = []
        for s in data.skills or []:
            key = normalize_name(s.name)
            row = current.get(key)
            if row is None:
                row = RequestSkill(name_norm=key)
            row.name, row.category, row.level, row.years = s.name, s.category, s.level, s.years
            rows.append(row)
        req.skills = rows


def create_request(db: Session, actor: User, data: RequestCreate) -> RecruitmentRequest:
    req = RecruitmentRequest(manager_id=actor.id, status="draft", stage=1, languages=[], tools=[])
    _apply_fields(req, data)
    db.add(req)
    db.flush()
    db.add(
        StatusHistory(
            entity_type="request",
            entity_id=req.id,
            from_status=None,
            to_status="draft",
            actor_id=actor.id,
        )
    )
    audit.record(
        db,
        actor_id=actor.id,
        action="request_created",
        entity_type="request",
        entity_id=req.public_id,
        after=request_snapshot(req),
    )
    db.refresh(req)
    return req


def update_request(
    db: Session, scope: Scope, actor: User, public_id: str, data: RequestUpdate
) -> RecruitmentRequest:
    req = get_request(db, scope, public_id, lock=True)
    check_version(req, data.version)
    if req.status not in EDITABLE:
        raise AppError(
            409,
            "invalid_status",
            "Only a draft or returned request can be edited",
            [{"status": req.status}],
        )
    before = request_snapshot(req)
    _apply_fields(req, data)
    req.version += 1
    db.flush()
    db.refresh(req)
    audit.record(
        db,
        actor_id=actor.id,
        action="request_updated",
        entity_type="request",
        entity_id=req.public_id,
        before=before,
        after=request_snapshot(req),
    )
    return req


def submit_request(
    db: Session, scope: Scope, actor: User, public_id: str, version: int
) -> RecruitmentRequest:
    req = get_request(db, scope, public_id, lock=True)
    check_version(req, version)
    try:
        engine.apply(db, "request", req, "submit", actor)
    except IncompleteSubmissionError as exc:
        # The request will roll back (422); the email is logged in its own transaction.
        notify_missing(actor, "demande de recrutement", req.public_id, exc.missing)
        raise
    req.submissions += 1
    db.add(
        RequestVersion(
            request_id=req.id,
            version_no=req.submissions,
            snapshot=request_snapshot(req),
            author_id=actor.id,
        )
    )
    db.flush()
    return req


def add_comment(
    db: Session, scope: Scope, actor: User, public_id: str, data: CommentIn
) -> RequestComment:
    req = get_request(db, scope, public_id)
    comment = RequestComment(request_id=req.id, author_id=actor.id, kind="comment", body=data.body,
                             submission_no=req.submissions)
    db.add(comment)
    db.flush()
    # The other side is told (and sees it unread) even after logging out: HR <-> the request's manager.
    others = {req.manager_id} if actor.role == Role.HR else active_role_ids(db, Role.HR)
    notify(
        db,
        others - {actor.id},
        "request_comment",
        "request",
        req.public_id,
        f"Nouveau message de {actor.full_name} sur « {req.title or req.public_id} »."[:500],
    )
    audit.record(
        db,
        actor_id=actor.id,
        action="request_comment_added",
        entity_type="request",
        entity_id=req.public_id,
        after={"comment": comment.public_id},
    )
    db.refresh(comment)
    return comment


def tracking(db: Session, scope: Scope, public_id: str) -> Tracking:
    req = get_request(db, scope, public_id)
    closed = req.status == "closed"
    terminal_rejected = req.status == "rejected"
    checklist = []
    for no, (code, label) in enumerate(STEPS, start=1):
        if terminal_rejected and no == 2:
            state = "rejected"
        elif terminal_rejected and no > 2:
            state = "pending"
        elif closed or no < req.stage:
            state = "done"
        elif no == req.stage:
            state = "current"
        else:
            state = "pending"
        checklist.append(ChecklistStep(step=no, code=code, label_fr=label, state=state))
    waiting = None if closed or terminal_rejected else STAGE_ACTOR[req.stage]
    history = [
        HistoryEntry(
            from_status=h.from_status,
            to_status=h.to_status,
            at=h.at,
            actor_id=actor_pid,
            reason=h.reason,
        )
        for h, actor_pid in repo.list_history(db, req.id)
    ]
    return Tracking(
        status=req.status, stage=req.stage, waiting_on=waiting, checklist=checklist, history=history
    )
