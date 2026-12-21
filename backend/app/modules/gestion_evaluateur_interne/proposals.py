"""Internal evaluator: an assessor's busy blocks, assessors free for a slot, interview proposals.

The calendar is a view over interviews (via interview_assignments) and unavailabilities: there
is no calendar table, so it can never disagree with the interviews.
"""

import unicodedata
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, not_found
from app.core.security import utcnow
from app.dependencies.scope import Scope
from app.models import Interview, InterviewAssignment, Role, Skill, StatusHistory, User, UserSkill
from app.modules.gestion_evaluateur_interne import repository as repo
from app.modules.gestion_evaluateur_interne.schemas import (
    AvailableAssessorOut,
    BusyBlockOut,
    ConflictOut,
    InterviewOut,
    InterviewProposalIn,
    SkillRefOut,
)
from app.modules.gestion_evaluateur_interne.service import (
    _application,
    _not_shortlisted,
    _raise_conflicts,
    _resolve_assignments,
    describe,
)
from app.services import audit, scheduling
from app.services.notify import notify
from app.services.templates_fr import INTERVIEW_TYPE_FR

MAX_RANGE_DAYS = 62


def _invalid(*items: tuple[str, str]) -> AppError:
    return AppError(
        422, "validation_error", "Invalid request", [{"path": p, "code": c} for p, c in items]
    )


def check_range(start: datetime, end: datetime, start_name: str, end_name: str) -> None:
    if end <= start:
        raise _invalid((f"query.{end_name}", "end_before_start"))
    if end - start > timedelta(days=MAX_RANGE_DAYS):
        raise _invalid((f"query.{end_name}", "range_too_long"))


def normalize(label: str) -> str:
    """Skill names are compared after Unicode normalization, case folding and space collapsing."""
    return " ".join(unicodedata.normalize("NFKC", label).casefold().split())


def _assessor(db: Session, public_id: str) -> User:
    u = db.scalar(
        select(User).where(
            User.public_id == public_id, User.role == Role.ASSESSOR, User.is_active.is_(True)
        )
    )
    if u is None:
        raise not_found("Assessor not found")
    return u


# ---- calendar (busy blocks only) ----


def assessor_calendar(
    db: Session, assessor_id: str, start: datetime, end: datetime
) -> list[BusyBlockOut]:
    check_range(start, end, "from", "to")
    u = _assessor(db, assessor_id)
    blocks = [
        BusyBlockOut(start=s, end=e, status=st)
        for s, e, st in repo.busy_blocks(db, u.id, start, end)
    ]
    blocks += [
        BusyBlockOut(start=s, end=e, status="unavailable")
        for s, e in repo.unavailability_map(db, {u.id}, start, end).get(u.id, [])
    ]
    return sorted(blocks, key=lambda b: (b.start, b.end))


# ---- free assessors for a slot ----


def available_assessors(
    db: Session, start: datetime, end: datetime, skills: list[str]
) -> list[AvailableAssessorOut]:
    check_range(start, end, "start", "end")
    wanted = {normalize(s) for s in skills if normalize(s)}
    users = repo.active_assessors(db)
    ids = {u.id for u in users}
    busy = repo.busy_map(db, ids, start, end)
    off = repo.unavailability_map(db, ids, start, end)
    held: dict[int, list[Skill]] = {}
    for uid, skill in db.execute(
        select(UserSkill.user_id, Skill)
        .join(Skill, Skill.id == UserSkill.skill_id)
        .where(UserSkill.user_id.in_(ids))
        .order_by(Skill.label)
    ):
        held.setdefault(uid, []).append(skill)
    out = []
    for u in users:
        if busy.get(u.id) or off.get(u.id):
            continue
        matched = [s for s in held.get(u.id, []) if normalize(s.label) in wanted]
        if wanted and not matched:
            continue
        out.append(
            AvailableAssessorOut(
                id=u.public_id,
                full_name=u.full_name,
                matched_skills=[SkillRefOut(id=s.public_id, label=s.label) for s in matched],
                matches=len(matched),
            )
        )
    out.sort(key=lambda a: (-a.matches, a.full_name.casefold(), a.id))
    return out


# ---- proposal ----


def check_proposal(
    db: Session,
    *,
    candidate_id: int,
    start: datetime,
    end: datetime,
    pairs: list[tuple[Skill, User]],
) -> list[ConflictOut]:
    """Every rule of a proposed slot. Returns all violations. Clashing interviews are not named:
    they may belong to another evaluator's scope."""
    out: list[ConflictOut] = []
    if not scheduling.within_working_hours(start, end):
        out.append(
            ConflictOut(
                code="outside_working_hours",
                message="Le créneau est en dehors des heures ouvrées "
                f"({scheduling.working_hours_label()}).",
            )
        )
    users = {u.id: u for _, u in pairs}
    busy = repo.busy_map(db, set(users), start, end)
    off = repo.unavailability_map(db, set(users), start, end)
    seen: set[int] = set()
    for skill, u in pairs:
        ref = {"skill_id": skill.public_id, "assessor_id": u.public_id}
        if u.role != Role.ASSESSOR or not u.is_active:
            out.append(
                ConflictOut(
                    code="not_an_assessor",
                    message=f"{u.full_name} n'est pas un assesseur actif.",
                    **ref,
                )
            )
            continue
        has_skill = db.scalar(
            select(UserSkill.id).where(UserSkill.user_id == u.id, UserSkill.skill_id == skill.id)
        )
        if has_skill is None:
            out.append(
                ConflictOut(
                    code="assessor_without_skill",
                    message=f"{u.full_name} ne possède pas la compétence « {skill.label} ».",
                    **ref,
                )
            )
        if u.id in seen:
            continue
        seen.add(u.id)
        if busy.get(u.id):
            out.append(
                ConflictOut(
                    code="assessor_double_booked",
                    message=f"{u.full_name} a déjà un entretien sur ce créneau.",
                    **ref,
                )
            )
        if off.get(u.id):
            out.append(
                ConflictOut(
                    code="assessor_unavailable",
                    message=f"{u.full_name} est indisponible sur ce créneau.",
                    **ref,
                )
            )
    if repo.candidate_busy(db, candidate_id, start, end):
        out.append(
            ConflictOut(
                code="candidate_overlap", message="Le candidat a déjà un entretien sur ce créneau."
            )
        )
    return out


def propose(db: Session, scope: Scope, actor: User, data: InterviewProposalIn) -> InterviewOut:
    if data.starts_at <= utcnow():
        raise _invalid(("body.starts_at", "in_past"))
    app, cand, _, req = _application(db, scope, data.application_id)
    pairs = _resolve_assignments(db, data.assessors, "body.assessors")  # type: ignore[arg-type]
    # Locks first, in one order (users by id, application, candidate); then the checks.
    repo.lock_for_planning(db, {u.id for _, u in pairs}, app.id, cand.id)
    db.refresh(app)
    issue = _not_shortlisted(app)
    conflicts = [issue] if issue else []
    conflicts += check_proposal(
        db, candidate_id=cand.id, start=data.starts_at, end=data.ends_at, pairs=pairs
    )
    _raise_conflicts(conflicts)

    iv = Interview(
        application_id=app.id,
        type=data.type,
        status="proposed",
        starts_at=data.starts_at,
        ends_at=data.ends_at,
        duration_minutes=int((data.ends_at - data.starts_at).total_seconds() // 60),
        location=data.place_or_link,
        preparation=data.preparation,
        planned_by=actor.id,
    )
    db.add(iv)
    db.flush()
    for skill, u in pairs:
        db.add(
            InterviewAssignment(
                interview_id=iv.id,
                skill_id=skill.id,
                assessor_id=u.id,
                status="active",
                response="pending",
                created_by=actor.id,
            )
        )
    granted = repo.ensure_assessor_access(db, req.id, {u.id for _, u in pairs})
    db.add(
        StatusHistory(
            entity_type="interview",
            entity_id=iv.id,
            from_status=None,
            to_status="proposed",
            actor_id=actor.id,
        )
    )
    audit.record(
        db,
        actor_id=actor.id,
        action="interview_proposed",
        entity_type="interview",
        entity_id=iv.public_id,
        after={
            "application": app.public_id,
            "type": iv.type,
            "starts_at": iv.starts_at.isoformat(),
            "ends_at": iv.ends_at.isoformat(),
            "assessors": [{"skill": s.public_id, "assessor": u.public_id} for s, u in pairs],
            "request_access_granted": [
                users.public_id for _, users in pairs if users.id in granted
            ],
        },
    )
    local = iv.starts_at.astimezone(scheduling.business_tz())
    notify(
        db,
        {u.id for _, u in pairs},
        "interview_proposed",
        "interview",
        iv.public_id,
        f"{INTERVIEW_TYPE_FR[iv.type]} proposé le {local:%d/%m/%Y à %H:%M} : merci de répondre.",
    )
    db.flush()
    db.refresh(iv)
    return describe(db, [iv])[0]
