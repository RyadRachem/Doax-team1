"""Internal evaluator (stage 7): planning, conflicts, dashboard, directory, replanning."""

from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, conflict, not_found
from app.core.security import random_token, sha256_hex, utcnow
from app.dependencies.pagination import Page
from app.dependencies.scope import Scope
from app.models import (
    Application,
    Availability,
    Candidate,
    Interview,
    InterviewAssignment,
    JobPosting,
    Role,
    Skill,
    StatusHistory,
    User,
    UserSkill,
)
from app.modules.gestion_evaluateur_interne import repository as repo
from app.modules.gestion_evaluateur_interne.schemas import (
    ApplicationOut,
    AssessorOut,
    AssessorPage,
    AssessorSkillOut,
    AssessorSkillsUpdate,
    AssignmentIn,
    AvailabilityOut,
    CandidateMessageOut,
    CandidateRef,
    CheckOut,
    ConflictOut,
    DashboardOut,
    InterviewAssessorOut,
    InterviewCancel,
    InterviewOut,
    InterviewPage,
    InterviewPlan,
    InterviewUpdate,
    PendingEvaluationOut,
    ReplanApplyIn,
    ReplanApplyOut,
    ReplanItemOut,
    ReplanResultItem,
    ReplanSide,
    SkillCreate,
    SkillOut,
    SlotOut,
    SlotsIn,
    SuggestionIn,
    SuggestionOut,
    SuggestionsOut,
    VacancyOut,
)
from app.services import (
    audit,
    language,
    links,
    scheduling,
    templates_en,
    templates_fr,
)
from app.services import messages as messages_service
from app.services.email import deliver_after_commit
from app.services.hooks import discard_after_commit
from app.services.workflow.engine import (
    move_interview,
    sync_reminders,
    withdraw_interview_assignment,
)

QUEUE_LIMIT = 50

# ---- small helpers ----


def _validation(path: str, code: str) -> AppError:
    return AppError(422, "validation_error", "Invalid request", [{"path": path, "code": code}])


def _skill(db: Session, public_id: str, path: str = "body.skill_id") -> Skill:
    s = db.scalar(select(Skill).where(Skill.public_id == public_id))
    if s is None:
        raise _validation(path, "unknown_skill")
    return s


def _user(db: Session, public_id: str, path: str) -> User:
    u = db.scalar(select(User).where(User.public_id == public_id))
    if u is None:
        raise _validation(path, "unknown_user")
    return u


def _resolve_assignments(
    db: Session, items: list[AssignmentIn], prefix: str = "body.assignments"
) -> list[tuple[Skill, User]]:
    return [
        (
            _skill(db, a.skill_id, f"{prefix}.{i}.skill_id"),
            _user(db, a.assessor_id, f"{prefix}.{i}.assessor_id"),
        )
        for i, a in enumerate(items)
    ]


def _local(d: datetime) -> datetime:
    return d.astimezone(scheduling.business_tz())


def _ref(public_id: str, name: str | None) -> CandidateRef:
    return CandidateRef(id=public_id, full_name=name)


def describe(db: Session, interviews: list[Interview]) -> list[InterviewOut]:
    """Batch description of interviews (one query per kind of data, not per interview)."""
    ids = [iv.id for iv in interviews]
    if not ids:
        return []
    ctx = repo.interview_context(db, ids)
    by_iv: dict[int, list] = defaultdict(list)
    for a, skill, user in repo.interview_assignments(db, ids):
        by_iv[a.interview_id].append((a, skill, user))
    submitted = repo.submitted_pairs(db, ids)
    langs = language.cv_languages(db, list({iv.application_id for iv in interviews}))
    out = []
    for iv in interviews:
        app_pid, cand_pid, cand_name, req_pid, title = ctx[iv.id]
        rows = by_iv[iv.id]
        active = {a.assessor_id for a, _, _ in rows if a.status == "active"}
        cv_lang = langs.get(iv.application_id)
        out.append(
            InterviewOut(
                id=iv.public_id,
                application_id=app_pid,
                candidate=_ref(cand_pid, cand_name),
                cv_language=cv_lang,
                email_language=language.email_language(cv_lang),
                request_id=req_pid,
                job_title=title,
                type=iv.type,
                status=iv.status,
                starts_at=iv.starts_at,
                ends_at=iv.ends_at,
                duration_minutes=iv.duration_minutes,
                location=iv.location,
                preparation=iv.preparation,
                confirmed_at=iv.confirmed_at,
                assessors=[_assessor_out(a, s, u) for a, s, u in rows],
                evaluations_submitted=sum(1 for uid in active if (iv.id, uid) in submitted),
                evaluations_expected=len(active),
                version=iv.version,
            )
        )
    return out


def _assessor_out(a: InterviewAssignment, s: Skill, u: User) -> InterviewAssessorOut:
    return InterviewAssessorOut(
        assignment_id=a.public_id,
        skill_id=s.public_id,
        skill_label=s.label,
        assessor_id=u.public_id,
        assessor_name=u.full_name,
        assessor_role=u.role.value,
        status=a.status,
        response=a.response,
        withdrawal_reason=a.withdrawal_reason,
        withdrawn_at=a.withdrawn_at,
    )


# ---- skills and assessor directory ----


def list_skills(db: Session) -> list[SkillOut]:
    return [
        SkillOut(id=s.public_id, label=s.label)
        for s in db.scalars(select(Skill).order_by(Skill.label))
    ]


def create_skill(db: Session, actor: User, data: SkillCreate) -> SkillOut:
    if db.scalar(select(Skill).where(func.lower(Skill.label) == data.label.lower())):
        raise conflict("skill_exists", "A skill with this label already exists")
    s = Skill(label=data.label)
    db.add(s)
    db.flush()
    audit.record(
        db,
        actor_id=actor.id,
        action="skill_created",
        entity_type="skill",
        entity_id=s.public_id,
        after={"label": s.label},
    )
    return SkillOut(id=s.public_id, label=s.label)


def _assessor_cards(db: Session, users: list[User]) -> list[AssessorOut]:
    ids = {u.id for u in users}
    now = utcnow()
    skills: dict[int, list[AssessorSkillOut]] = defaultdict(list)
    for us, sk in db.execute(
        select(UserSkill, Skill)
        .join(Skill, Skill.id == UserSkill.skill_id)
        .where(UserSkill.user_id.in_(ids))
        .order_by(UserSkill.level.desc(), Skill.label)
    ):
        skills[us.user_id].append(
            AssessorSkillOut(skill_id=sk.public_id, label=sk.label, level=us.level)
        )
    avail: dict[int, list[AvailabilityOut]] = defaultdict(list)
    for a in db.scalars(
        select(Availability)
        .where(
            Availability.user_id.in_(ids),
            Availability.ends_at > now,
            Availability.starts_at < now + timedelta(days=scheduling.SEARCH_HORIZON_DAYS),
        )
        .order_by(Availability.starts_at)
    ):
        avail[a.user_id].append(
            AvailabilityOut(id=a.public_id, starts_at=a.starts_at, ends_at=a.ends_at)
        )
    ws, we = scheduling.week_bounds(now)
    week = repo.interview_counts(db, ids, ws, we)
    upcoming = repo.interview_counts(db, ids, now)
    return [
        AssessorOut(
            id=u.public_id,
            full_name=u.full_name,
            skills=skills[u.id],
            availabilities=avail[u.id],
            interviews_this_week=week.get(u.id, 0),
            upcoming_interviews=upcoming.get(u.id, 0),
        )
        for u in users
    ]


def list_assessors(db: Session, page: Page, q: str | None, skill_id: str | None) -> AssessorPage:
    stmt = select(User).where(User.role == Role.ASSESSOR, User.is_active.is_(True))
    if q:
        stmt = stmt.where(User.full_name.ilike(f"%{q}%"))
    if skill_id:
        skill = _skill(db, skill_id, "query.skill_id")
        stmt = stmt.where(
            select(UserSkill.id)
            .where(UserSkill.user_id == User.id, UserSkill.skill_id == skill.id)
            .exists()
        )
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    users = list(
        db.scalars(stmt.order_by(User.full_name, User.id).offset(page.offset).limit(page.page_size))
    )
    return AssessorPage(
        items=_assessor_cards(db, users), page=page.page, page_size=page.page_size, total=total
    )


def update_assessor_skills(
    db: Session, actor: User, assessor_id: str, data: AssessorSkillsUpdate
) -> AssessorOut:
    user = db.scalar(select(User).where(User.public_id == assessor_id, User.role == Role.ASSESSOR))
    if user is None:
        raise not_found("Assessor not found")
    wanted = {
        _skill(db, s.skill_id, f"body.skills.{i}.skill_id").id: s.level
        for i, s in enumerate(data.skills)
    }
    current = {
        us.skill_id: us for us in db.scalars(select(UserSkill).where(UserSkill.user_id == user.id))
    }
    before = {str(k): v.level for k, v in current.items()}
    for skill_id, row in current.items():
        if skill_id not in wanted:
            db.delete(row)
    for skill_id, level in wanted.items():
        if skill_id in current:
            current[skill_id].level = level
        else:
            db.add(UserSkill(user_id=user.id, skill_id=skill_id, level=level))
    db.flush()
    audit.record(
        db,
        actor_id=actor.id,
        action="assessor_skills_updated",
        entity_type="user",
        entity_id=user.public_id,
        before={"skills": before},
        after={"skills": {str(k): v for k, v in wanted.items()}},
    )
    return _assessor_cards(db, [user])[0]


# ---- suggestions and slots ----


def _interview_internal_id(db: Session, scope: Scope, public_id: str | None) -> int | None:
    if public_id is None:
        return None
    iv = repo.get_interview(db, scope, public_id)
    if iv is None:
        raise not_found("Interview not found")
    return iv.id


def suggest(
    db: Session,
    scope: Scope,
    skill: Skill,
    start: datetime,
    end: datetime,
    exclude_interview_id: int | None = None,
    exclude_users: set[int] | None = None,
):
    users = [u for u in repo.active_assessors(db) if u.id not in (exclude_users or set())]
    ids = {u.id for u in users}
    levels = repo.skill_levels(db, skill.id)
    avail = repo.availability_map(db, ids, start, end)
    busy = repo.busy_map(db, ids, start, end, exclude_interview_id)
    ws, we = scheduling.week_bounds(start)
    loads = repo.interview_counts(db, ids, ws, we)
    facts = [
        scheduling.AssessorFacts(
            user_id=u.id,
            public_id=u.public_id,
            full_name=u.full_name,
            level=levels.get(u.id),
            availability=avail.get(u.id, []),
            busy=busy.get(u.id, []),
            week_load=loads.get(u.id, 0),
        )
        for u in users
    ]
    return scheduling.rank_suggestions(facts, skill.label, start, end)


def _suggestion_out(s: scheduling.Suggestion) -> SuggestionOut:
    return SuggestionOut(
        assessor_id=s.facts.public_id,
        full_name=s.facts.full_name,
        level=s.facts.level,
        interviews_this_week=s.facts.week_load,
        eligible=s.eligible,
        reasons=s.reasons,
    )


def suggestions(db: Session, scope: Scope, data: SuggestionIn) -> SuggestionsOut:
    skill = _skill(db, data.skill_id)
    start = data.starts_at
    end = start + timedelta(minutes=data.duration_minutes)
    exclude = _interview_internal_id(db, scope, data.interview_id)
    eligible, excluded = suggest(db, scope, skill, start, end, exclude)
    return SuggestionsOut(
        skill_id=skill.public_id,
        starts_at=start,
        ends_at=end,
        suggestions=[_suggestion_out(s) for s in eligible],
        excluded=[_suggestion_out(s) for s in excluded],
    )


def slots(db: Session, scope: Scope, data: SlotsIn) -> list[SlotOut]:
    users = [_user(db, pid, f"body.assessor_ids.{i}") for i, pid in enumerate(data.assessor_ids)]
    for i, u in enumerate(users):
        if u.role != Role.ASSESSOR or not u.is_active:
            raise _validation(f"body.assessor_ids.{i}", "not_an_assessor")
    start = max(data.from_time or utcnow(), utcnow())
    end = start + timedelta(days=scheduling.SEARCH_HORIZON_DAYS + 1)
    ids = {u.id for u in users}
    exclude = _interview_internal_id(db, scope, data.interview_id)
    avail = repo.availability_map(db, ids, start, end)
    busy = repo.busy_map(db, ids, start, end, exclude)
    cand_busy: list = []
    if data.application_id:
        row = repo.get_application(db, scope, data.application_id)
        if row is None:
            raise not_found("Application not found")
        cand_busy = [
            (s, e) for s, e, _ in repo.candidate_busy(db, row[0].candidate_id, start, end, exclude)
        ]
    found = scheduling.compatible_slots(
        availabilities=[avail.get(u.id, []) for u in users],
        busy=[[(s, e) for s, e, _ in busy.get(u.id, [])] for u in users],
        candidate_busy=cand_busy,
        duration_minutes=data.duration_minutes,
        start_from=start,
        limit=data.limit,
    )
    return [SlotOut(starts_at=s, ends_at=e) for s, e in found]


# ---- conflicts ----


def check_slot(
    db: Session,
    *,
    candidate_id: int,
    start: datetime,
    end: datetime,
    pairs: list[tuple[Skill, User]],
    exclude_interview_id: int | None = None,
    interview_ref: str | None = None,
) -> list[ConflictOut]:
    """Every rule a planned slot must satisfy. Returns all conflicts, in a stable order."""
    out: list[ConflictOut] = []

    def add(code: str, message: str, **kw) -> None:
        out.append(ConflictOut(code=code, message=message, interview_id=interview_ref, **kw))

    if not scheduling.within_working_hours(start, end):
        add(
            "outside_working_hours",
            f"Le créneau est en dehors des heures ouvrées ({scheduling.working_hours_label()}).",
        )
    if start <= utcnow():
        add("slot_in_past", "Le créneau est déjà passé.")
    users = {u.id: u for _, u in pairs}
    avail = repo.availability_map(db, set(users), start, end)
    busy = repo.busy_map(db, set(users), start, end, exclude_interview_id)
    checked: set[int] = set()
    for skill, u in pairs:
        if u.role != Role.ASSESSOR or not u.is_active:
            add(
                "not_an_assessor",
                f"{u.full_name} n'est pas un assesseur actif.",
                skill_id=skill.public_id,
                assessor_id=u.public_id,
            )
            continue
        level = db.scalar(
            select(UserSkill.level).where(UserSkill.user_id == u.id, UserSkill.skill_id == skill.id)
        )
        if level is None:
            add(
                "assessor_without_skill",
                f"{u.full_name} ne possède pas la compétence « {skill.label} ».",
                skill_id=skill.public_id,
                assessor_id=u.public_id,
            )
        if u.id in checked:
            continue
        checked.add(u.id)
        if not scheduling.covers(avail.get(u.id, []), start, end):
            add(
                "assessor_unavailable",
                f"{u.full_name} n'est pas disponible sur tout le créneau.",
                skill_id=skill.public_id,
                assessor_id=u.public_id,
            )
        clash = next(
            (b for b in busy.get(u.id, []) if scheduling.overlaps(b[0], b[1], start, end)), None
        )
        if clash:
            out.append(
                ConflictOut(
                    code="assessor_double_booked",
                    message=(
                        f"{u.full_name} a déjà un entretien de {_local(clash[0]):%H:%M} "
                        f"à {_local(clash[1]):%H:%M} ce jour-là."
                    ),
                    skill_id=skill.public_id,
                    assessor_id=u.public_id,
                    interview_id=interview_ref or clash[2],
                )
            )
    for s, e, pid in repo.candidate_busy(db, candidate_id, start, end, exclude_interview_id):
        out.append(
            ConflictOut(
                code="candidate_overlap",
                message=(
                    f"Le candidat a déjà un entretien de {_local(s):%H:%M} à {_local(e):%H:%M}."
                ),
                interview_id=interview_ref or pid,
            )
        )
    return out


def _raise_conflicts(conflicts: list[ConflictOut]) -> None:
    if conflicts:
        first = conflicts[0]
        raise AppError(409, first.code, first.message, [c.model_dump() for c in conflicts])


# ---- planning ----


def _application(db: Session, scope: Scope, public_id: str, lock: bool = False):
    row = repo.get_application(db, scope, public_id, lock=lock)
    if row is None:
        raise not_found("Application not found")
    return row


def _not_shortlisted(app: Application) -> ConflictOut | None:
    if app.status != "shortlisted":
        return ConflictOut(
            code="not_shortlisted",
            message="Seule une candidature présélectionnée peut être planifiée.",
        )
    return None


def check_plan(db: Session, scope: Scope, application_id: str, data: InterviewPlan) -> CheckOut:
    app, cand, _, _ = _application(db, scope, application_id)
    pairs = _resolve_assignments(db, data.assignments)
    end = data.starts_at + timedelta(minutes=data.duration_minutes)
    conflicts = [c for c in [_not_shortlisted(app)] if c]
    conflicts += check_slot(db, candidate_id=cand.id, start=data.starts_at, end=end, pairs=pairs)
    return CheckOut(ok=not conflicts, conflicts=conflicts)


def _new_token(iv: Interview) -> str:
    token = random_token(32)
    iv.confirmation_token_hash = sha256_hex(token)
    return token


def _email_block(db: Session, iv: Interview) -> dict:
    """Facts of one interview for a candidate e-mail, with freshly signed links."""
    people = db.execute(
        select(User.full_name, Skill.label)
        .join(InterviewAssignment, InterviewAssignment.assessor_id == User.id)
        .join(Skill, Skill.id == InterviewAssignment.skill_id)
        .where(InterviewAssignment.interview_id == iv.id, InterviewAssignment.status == "active")
        .order_by(InterviewAssignment.id)
    ).all()
    s, e = _local(iv.starts_at), _local(iv.ends_at)
    return {
        "type": iv.type,
        "date": f"{s:%d/%m/%Y}",
        "start": f"{s:%H:%M}",
        "end": f"{e:%H:%M}",
        "location": iv.location,
        "preparation": iv.preparation,
        "assessors": [(n, lbl) for n, lbl in people],
        **links.urls(iv, _application_public_id(db, iv)),
    }


def _application_public_id(db: Session, iv: Interview) -> str:
    return db.scalar(select(Application.public_id).where(Application.id == iv.application_id))


def _queue_candidate_email(
    db: Session, cand: Candidate, purpose: str, ref: str, subject_body
) -> bool:
    if not cand.email:
        return False
    subject, body = subject_body
    deliver_after_commit(
        db, purpose=purpose, to=cand.email, subject=subject, body=body, object_ref=ref
    )
    return True


def candidate_templates(db: Session, iv: Interview):
    """French or English templates from the candidate's CV language (French fallback)."""
    lang = language.email_language(
        language.cv_languages(db, [iv.application_id])[iv.application_id]
    )
    return templates_en if lang == "en" else templates_fr


def send_invitation(db: Session, iv: Interview, token: str | None = None) -> bool:
    """The server's candidate invitation (direct planning, or every assessor accepted), queued
    after commit, in the candidate's language, with signed confirm / reschedule links."""
    cand, title = db.execute(
        select(Candidate, JobPosting.title)
        .join(Application, Application.candidate_id == Candidate.id)
        .join(JobPosting, JobPosting.id == Application.posting_id)
        .where(Application.id == iv.application_id)
    ).one()
    return _queue_candidate_email(
        db,
        cand,
        "interview_invitation",
        iv.public_id,
        candidate_templates(db, iv).interview_invitation(
            cand.full_name or "", title or "", _email_block(db, iv)
        ),
    )


def _request_id(db: Session, iv: Interview) -> int:
    return db.scalar(
        select(JobPosting.request_id)
        .join(Application, Application.posting_id == JobPosting.id)
        .where(Application.id == iv.application_id)
    )


def _has_pending(db: Session, iv: Interview) -> bool:
    return (
        db.scalar(
            select(InterviewAssignment.id)
            .where(
                InterviewAssignment.interview_id == iv.id,
                InterviewAssignment.status == "active",
                InterviewAssignment.response == "pending",
            )
            .limit(1)
        )
        is not None
    )


def plan_interview(
    db: Session, scope: Scope, actor: User, application_id: str, data: InterviewPlan
) -> InterviewOut:
    app, cand, posting, req = _application(db, scope, application_id)
    pairs = _resolve_assignments(db, data.assignments)
    repo.lock_for_planning(db, {u.id for _, u in pairs}, app.id, cand.id)
    db.refresh(app)
    issue = _not_shortlisted(app)
    if issue:
        raise conflict(issue.code, issue.message, [issue.model_dump()])
    start = data.starts_at
    end = start + timedelta(minutes=data.duration_minutes)
    _raise_conflicts(check_slot(db, candidate_id=cand.id, start=start, end=end, pairs=pairs))

    # Direct planning: the evaluator assigns the assessors, the candidate is invited at once.
    iv = Interview(
        application_id=app.id,
        type=data.type,
        status="invited",
        starts_at=start,
        ends_at=end,
        duration_minutes=data.duration_minutes,
        location=data.location,
        planned_by=actor.id,
    )
    _new_token(iv)  # marks the interview as invited (legacy confirmation token)
    db.add(iv)
    db.flush()
    for skill, u in pairs:
        db.add(
            InterviewAssignment(
                interview_id=iv.id,
                skill_id=skill.id,
                assessor_id=u.id,
                status="active",
                response="accepted",
                responded_at=utcnow(),
                created_by=actor.id,
            )
        )
    repo.ensure_assessor_access(db, req.id, {u.id for _, u in pairs})
    db.add(
        StatusHistory(
            entity_type="interview",
            entity_id=iv.id,
            from_status=None,
            to_status="invited",
            actor_id=actor.id,
        )
    )
    audit.record(
        db,
        actor_id=actor.id,
        action="interview_planned",
        entity_type="interview",
        entity_id=iv.public_id,
        after={
            "application": app.public_id,
            "type": iv.type,
            "starts_at": start.isoformat(),
            "duration_minutes": iv.duration_minutes,
            "assessors": [{"skill": s.public_id, "assessor": u.public_id} for s, u in pairs],
        },
    )
    db.flush()
    sync_reminders(db, iv)
    send_invitation(db, iv)
    db.refresh(iv)
    return describe(db, [iv])[0]


def _interview(db: Session, scope: Scope, public_id: str, lock: bool = False) -> Interview:
    iv = repo.get_interview(db, scope, public_id, lock=lock)
    if iv is None:
        raise not_found("Interview not found")
    return iv


def get_interview(db: Session, scope: Scope, public_id: str) -> InterviewOut:
    return describe(db, [_interview(db, scope, public_id)])[0]


INTERVIEW_SORTS = {
    "starts_at": (Interview.starts_at.asc(),),
    "-starts_at": (Interview.starts_at.desc(),),
    "status": (Interview.status.asc(), Interview.starts_at.asc()),
}


def list_interviews(
    db: Session,
    scope: Scope,
    page: Page,
    *,
    status: list[str] | None,
    assessor_id: str | None,
    date_from: datetime | None,
    date_to: datetime | None,
    q: str | None,
    sort: str,
) -> InterviewPage:
    stmt = repo.visible_interviews(scope)
    if status:
        stmt = stmt.where(Interview.status.in_(status))
    if assessor_id:
        stmt = stmt.where(
            select(InterviewAssignment.id)
            .join(User, User.id == InterviewAssignment.assessor_id)
            .where(
                InterviewAssignment.interview_id == Interview.id,
                User.public_id == assessor_id,
                InterviewAssignment.status == "active",
            )
            .exists()
        )
    if date_from:
        stmt = stmt.where(Interview.starts_at >= date_from)
    if date_to:
        stmt = stmt.where(Interview.starts_at < date_to)
    if q:
        stmt = stmt.where(Candidate.full_name.ilike(f"%{q}%"))
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = list(
        db.scalars(
            stmt.order_by(*INTERVIEW_SORTS[sort], Interview.id)
            .offset(page.offset)
            .limit(page.page_size)
        )
    )
    return InterviewPage(
        items=describe(db, rows), page=page.page, page_size=page.page_size, total=total
    )


def _check_version(iv: Interview, version: int) -> None:
    if iv.version != version:
        raise conflict("stale_version", "The interview was modified by someone else")


def update_interview(db: Session, scope: Scope, actor: User, public_id: str, data: InterviewUpdate):
    iv = _interview(db, scope, public_id, lock=True)
    _check_version(iv, data.version)
    if iv.status not in ("proposed", "invited", "confirmed", "to_reschedule"):
        raise conflict("invalid_status", "This interview can no longer be modified")
    before = {"type": iv.type, "location": iv.location}
    if data.type is not None:
        iv.type = data.type
    if data.location is not None:
        iv.location = data.location
    iv.version += 1
    if before != {"type": iv.type, "location": iv.location}:
        links.bump(iv)  # the details in earlier e-mails are outdated
        db.flush()
        sync_reminders(db, iv)  # the reminder must show the new details
    db.flush()
    audit.record(
        db,
        actor_id=actor.id,
        action="interview_updated",
        entity_type="interview",
        entity_id=iv.public_id,
        before=before,
        after={"type": iv.type, "location": iv.location},
    )
    return describe(db, [iv])[0]


def cancel_interview(db: Session, scope: Scope, actor: User, public_id: str, data: InterviewCancel):
    iv = _interview(db, scope, public_id, lock=True)
    _check_version(iv, data.version)
    move_interview(db, iv, "cancelled", actor.id, data.reason)
    links.bump(iv)
    db.flush()
    return describe(db, [iv])[0]


def remind(db: Session, scope: Scope, actor: User, public_id: str) -> int:
    iv = _interview(db, scope, public_id)
    if iv.status not in ("invited", "confirmed", "held") or iv.starts_at > utcnow():
        raise conflict("nothing_to_remind", "Reminders are sent for interviews already started")
    cand_name = (
        db.scalar(
            select(Candidate.full_name)
            .join(Application, Application.candidate_id == Candidate.id)
            .where(Application.id == iv.application_id)
        )
        or ""
    )
    submitted = {a for _, a in repo.submitted_pairs(db, [iv.id])}
    missing = db.scalars(
        select(User)
        .join(InterviewAssignment, InterviewAssignment.assessor_id == User.id)
        .where(InterviewAssignment.interview_id == iv.id, InterviewAssignment.status == "active")
        .distinct()
    ).all()
    missing = [u for u in missing if u.id not in submitted]
    when = f"{_local(iv.starts_at):%d/%m/%Y %H:%M}"
    for u in missing:
        subject, body = templates_fr.evaluation_reminder(u.full_name, cand_name, when)
        deliver_after_commit(
            db,
            purpose="evaluation_reminder",
            to=u.email,
            subject=subject,
            body=body,
            subject_user_id=u.id,
            object_ref=iv.public_id,
        )
    audit.record(
        db,
        actor_id=actor.id,
        action="evaluation_reminder_sent",
        entity_type="interview",
        entity_id=iv.public_id,
        after={"assessors": [u.public_id for u in missing]},
    )
    return len(missing)


# ---- dashboard ----


def dashboard(db: Session, scope: Scope) -> DashboardOut:
    to_schedule = db.execute(
        repo.visible_applications(scope)
        .where(Application.status == "shortlisted", ~repo.booked_interview_exists(Application.id))
        .order_by(Application.created_at, Application.id)
        .limit(QUEUE_LIMIT)
    ).all()
    to_reschedule = list(
        db.scalars(
            repo.visible_interviews(scope)
            .where(Interview.status == "to_reschedule")
            .order_by(Interview.starts_at, Interview.id)
            .limit(QUEUE_LIMIT)
        )
    )
    pending = list(
        db.scalars(
            repo.visible_interviews(scope)
            .where(
                Interview.status.in_(("invited", "confirmed", "held")),
                Interview.starts_at <= utcnow(),
            )
            .order_by(Interview.starts_at, Interview.id)
            .limit(QUEUE_LIMIT)
        )
    )
    pending_out = []
    if pending:
        submitted = repo.submitted_pairs(db, [iv.id for iv in pending])
        rows = repo.interview_assignments(db, [iv.id for iv in pending])
        for iv, desc in zip(pending, describe(db, pending), strict=True):
            missing = {
                u.public_id: u.full_name
                for a, _, u in rows
                if a.interview_id == iv.id
                and a.status == "active"
                and (iv.id, u.id) not in submitted
            }
            pending_out.append(
                PendingEvaluationOut(
                    interview=desc,
                    submitted=desc.evaluations_submitted,
                    expected=desc.evaluations_expected,
                    missing_assessors=[_ref(k, v) for k, v in missing.items()],
                )
            )
    app_langs = language.cv_languages(db, [a.id for a, _, _, _ in to_schedule])
    return DashboardOut(
        to_schedule=[
            ApplicationOut(
                id=a.public_id,
                candidate=_ref(c.public_id, c.full_name),
                cv_language=app_langs.get(a.id),
                email_language=language.email_language(app_langs.get(a.id)),
                request_id=r.public_id,
                job_title=p.title,
                status=a.status,
            )
            for a, c, p, r in to_schedule
        ],
        to_reschedule=describe(db, to_reschedule),
        pending_evaluations=pending_out,
    )


# ---- replanning ----


def _skills_of(rows) -> dict[int, Skill]:
    return {s.id: s for _, s, _ in rows}


def replanning_queue(db: Session, scope: Scope) -> list[ReplanItemOut]:
    ivs = list(
        db.scalars(
            repo.visible_interviews(scope)
            .where(Interview.status == "to_reschedule")
            .order_by(Interview.starts_at, Interview.id)
            .limit(QUEUE_LIMIT)
        )
    )
    out = []
    for iv, desc in zip(ivs, describe(db, ivs), strict=True):
        rows = repo.interview_assignments(db, [iv.id])
        active_skills = {a.skill_id for a, _, _ in rows if a.status == "active"}
        withdrew = {a.assessor_id for a, _, _ in rows if a.status == "withdrawn"}
        vacancies = []
        for skill_id, skill in _skills_of(rows).items():
            if skill_id in active_skills:
                continue
            last = next(
                (
                    r
                    for r in reversed(rows)
                    if r[0].skill_id == skill_id and r[0].status == "withdrawn"
                ),
                None,
            )
            eligible, _ = suggest(db, scope, skill, iv.starts_at, iv.ends_at, iv.id, withdrew)
            vacancies.append(
                VacancyOut(
                    skill_id=skill.public_id,
                    skill_label=skill.label,
                    withdrawn_assessor=_ref(last[2].public_id, last[2].full_name) if last else None,
                    withdrawal_reason=last[0].withdrawal_reason if last else None,
                    suggestions=[_suggestion_out(s) for s in eligible],
                )
            )
        out.append(ReplanItemOut(interview=desc, vacancies=vacancies))
    return out


def _side(db: Session, iv: Interview) -> ReplanSide:
    rows = repo.interview_assignments(db, [iv.id])
    return ReplanSide(
        status=iv.status,
        starts_at=iv.starts_at,
        ends_at=iv.ends_at,
        assessors=[_assessor_out(a, s, u) for a, s, u in rows if a.status == "active"],
    )


def apply_replanning(db: Session, scope: Scope, actor: User, data: ReplanApplyIn) -> ReplanApplyOut:
    """All changes or none. Option "replace" keeps the slot; option "reschedule" moves the
    interview. When `approval` + `messages` are supplied, the approved emails are verified,
    persisted, and sent (strictly one per affected candidate, including on `replace`)."""
    content_sha256: str | None = None
    if not data.dry_run and data.messages:
        content_sha256 = messages_service.verify_approval(actor, data.approval, data.messages)

    ivs: dict[str, Interview] = {}
    for c in sorted(data.changes, key=lambda c: c.interview_id):
        iv = _interview(db, scope, c.interview_id, lock=True)
        _check_version(iv, c.version)
        ivs[c.interview_id] = iv

    app_ids = list({iv.application_id for iv in ivs.values()})
    cv_langs = language.cv_languages(db, app_ids)

    conflicts: list[ConflictOut] = []
    items: list[ReplanResultItem] = []
    reschedule_mail: dict[int, list[tuple[Interview, str]]] = defaultdict(list)
    invite_mail: list[tuple[Interview, str]] = []
    affected_interviews: dict[str, tuple[Interview, Candidate]] = {}
    approved_cands = {m.candidate_id for m in data.messages} if not data.dry_run else set()
    now = utcnow()

    for idx, c in enumerate(data.changes):
        iv = ivs[c.interview_id]
        allowed = (
            ("to_reschedule",)
            if c.option == "replace"
            else ("to_reschedule", "invited", "confirmed")
        )
        if iv.status not in allowed:
            conflicts.append(
                ConflictOut(
                    code="invalid_status",
                    interview_id=iv.public_id,
                    message="Cet entretien ne peut pas être replanifié dans son statut actuel.",
                )
            )
            continue
        before = _side(db, iv)
        rows = repo.interview_assignments(db, [iv.id])
        all_skills = _skills_of(rows)
        active = {a.skill_id: (a, u) for a, _, u in rows if a.status == "active"}
        new_pairs = _resolve_assignments(db, c.assignments, f"body.changes.{idx}.assignments")
        unknown = [s for s, _ in new_pairs if s.id not in all_skills]
        if unknown:
            raise _validation(f"body.changes.{idx}.assignments", "skill_not_in_interview")
        final: dict[int, tuple[Skill, User]] = {
            sid: (all_skills[sid], u) for sid, (_, u) in active.items()
        }
        for s, u in new_pairs:
            final[s.id] = (s, u)
        vacant = [all_skills[sid] for sid in all_skills if sid not in final]
        for s in vacant:
            conflicts.append(
                ConflictOut(
                    code="vacancy_not_filled",
                    skill_id=s.public_id,
                    interview_id=iv.public_id,
                    message=f"Aucun assesseur pour « {s.label} ».",
                )
            )
        start = c.starts_at if c.option == "reschedule" else iv.starts_at
        end = start + timedelta(minutes=iv.duration_minutes)
        app = db.get(Application, iv.application_id)
        repo.lock_users(db, {u.id for _, u in final.values()})
        found = check_slot(
            db,
            candidate_id=app.candidate_id,
            start=start,
            end=end,
            pairs=list(final.values()),
            exclude_interview_id=iv.id,
            interview_ref=iv.public_id,
        )
        conflicts += found
        if vacant or found:
            continue

        # Apply this change (flushed, so the next changes are checked against it).
        # Never invited (an assessor declined the proposal): new assessors are asked too.
        never_invited = iv.confirmation_token_hash is None
        for s, u in new_pairs:
            old = active.get(s.id)
            if old and old[1].id == u.id:
                continue
            if old:
                withdraw_interview_assignment(old[0], "Remplacé lors de la replanification", now)
            db.add(
                InterviewAssignment(
                    interview_id=iv.id,
                    skill_id=s.id,
                    assessor_id=u.id,
                    status="active",
                    response="pending" if never_invited else "accepted",
                    responded_at=None if never_invited else now,
                    created_by=actor.id,
                )
            )
            audit.record(
                db,
                actor_id=actor.id,
                action="interview_assessor_replaced",
                entity_type="interview",
                entity_id=iv.public_id,
                before={"skill": s.public_id, "assessor": old[1].public_id if old else None},
                after={"skill": s.public_id, "assessor": u.public_id},
            )
        repo.ensure_assessor_access(db, _request_id(db, iv), {u.id for _, u in final.values()})
        links.bump(iv)  # new assessor or new slot: links of earlier e-mails stop working
        db.flush()
        notified = False
        if c.option == "reschedule":
            iv.starts_at, iv.ends_at = start, end
            iv.confirmed_at = None
        if never_invited and _has_pending(db, iv):
            # Back to the assessors; the candidate is invited once they all accept.
            move_interview(db, iv, "proposed", actor.id, "proposal_restarted")
        elif never_invited:
            token = _new_token(iv)
            move_interview(db, iv, "invited", actor.id, "assessors_complete")
            invite_mail.append((iv, token))
            notified = True
        elif c.option == "replace":
            move_interview(
                db,
                iv,
                "confirmed" if iv.confirmed_at else "invited",
                actor.id,
                "assessor_replaced",
            )
        else:
            token = _new_token(iv)
            move_interview(db, iv, "invited", actor.id, "rescheduled")
            reschedule_mail[app.candidate_id].append((iv, token))
            notified = True
        after_audit = {
            "starts_at": iv.starts_at.isoformat(),
            "status": iv.status,
            "version": iv.version,
            "option": c.option,
        }
        if not data.dry_run and data.approval is not None and content_sha256 is not None:
            after_audit["approval"] = {
                "pending_action_id": data.approval.pending_action_id,
                "approved_by": data.approval.approved_by,
                "approved_at": data.approval.approved_at.isoformat(),
                "content_sha256": content_sha256,
            }
        audit.record(
            db,
            actor_id=actor.id,
            action="interview_replanned",
            entity_type="interview",
            entity_id=iv.public_id,
            before={
                "starts_at": before.starts_at.isoformat(),
                "status": before.status,
                "version": iv.version - 1,
            },
            after=after_audit,
        )
        db.flush()
        cand = db.get(Candidate, app.candidate_id)
        affected_interviews[iv.public_id] = (iv, cand)
        cv_lang = cv_langs.get(app.id)
        items.append(
            ReplanResultItem(
                interview_id=iv.public_id,
                candidate_id=cand.public_id,
                cv_language=cv_lang,
                email_language=language.email_language(cv_lang),
                option=c.option,
                before=before,
                after=_side(db, iv),
                candidate_notified=notified or cand.public_id in approved_cands,
            )
        )

    _raise_conflicts(conflicts)

    if data.dry_run:
        db.rollback()
        discard_after_commit(db)
        return ReplanApplyOut(applied=False, items=items, emails_queued=0, messages=[])

    emails = 0
    msg_rows = []
    if data.messages and data.approval is not None and content_sha256 is not None:
        msg_rows = messages_service.queue_approved_messages(
            db,
            scope,
            actor,
            data.approval,
            data.messages,
            content_sha256=content_sha256,
            allowed_interviews=affected_interviews,
        )
        emails += len(msg_rows)

    for iv, token in invite_mail:
        app = db.get(Application, iv.application_id)
        cand = db.get(Candidate, app.candidate_id)
        if cand.public_id in approved_cands:
            continue
        if send_invitation(db, iv, token):
            emails += 1
    for cand_id, entries in reschedule_mail.items():
        cand = db.get(Candidate, cand_id)
        if cand.public_id in approved_cands:
            continue
        title = (
            db.scalar(
                select(JobPosting.title)
                .join(Application, Application.posting_id == JobPosting.id)
                .where(Application.id == entries[0][0].application_id)
            )
            or ""
        )
        blocks = [_email_block(db, iv) for iv, _ in entries]
        if _queue_candidate_email(
            db,
            cand,
            "interview_rescheduled",
            entries[0][0].public_id,
            candidate_templates(db, entries[0][0]).interviews_rescheduled(
                cand.full_name or "", title, blocks
            ),
        ):
            emails += 1
        else:
            for it in items:
                if it.interview_id in {iv.public_id for iv, _ in entries}:
                    it.candidate_notified = False

    return ReplanApplyOut(
        applied=True,
        items=items,
        emails_queued=emails,
        messages=[
            CandidateMessageOut(**d) for d in messages_service.describe_messages(db, msg_rows)
        ],
    )


# ---- candidate confirmation (public, by token) ----


def confirm_by_token(db: Session, token: str):
    iv = db.scalar(
        select(Interview)
        .where(Interview.confirmation_token_hash == sha256_hex(token))
        .with_for_update()
    )
    if iv is None:
        raise not_found("Invitation not found")
    if iv.status == "invited":
        if iv.starts_at <= utcnow():
            raise conflict("interview_past", "This interview has already taken place")
        iv.confirmed_at = utcnow()
        move_interview(db, iv, "confirmed", None, "candidate_confirmed")
    elif iv.status != "confirmed":
        raise conflict("not_confirmable", "This invitation can no longer be confirmed")
    db.flush()
    return iv
