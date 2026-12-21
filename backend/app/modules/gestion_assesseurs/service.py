"""Assessor (stage 7): my interviews, preparation, CV, evaluation, availability, withdrawal.

An assessor sees an interview only through his scope (repository.py): any other interview is 404.
His own submitted evaluation stays readable.
"""

from collections import defaultdict
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, conflict, forbidden, not_found
from app.core.security import utcnow
from app.dependencies.pagination import Page
from app.dependencies.scope import Scope
from app.models import (
    Application,
    Availability,
    Candidate,
    CandidateDocument,
    CvProfile,
    Evaluation,
    EvaluationScore,
    Interview,
    InterviewAssignment,
    JobPosting,
    RecruitmentRequest,
    RequestSkill,
    Skill,
    User,
)
from app.modules.gestion_assesseurs import repository as repo
from app.modules.gestion_assesseurs.schemas import (
    AvailabilityIn,
    AvailabilityOut,
    CandidateSummary,
    CvOut,
    EvaluationDraftIn,
    EvaluationOut,
    MyInterviewOut,
    MyInterviewPage,
    OfferRequirements,
    PeriodWithdrawIn,
    PeriodWithdrawOut,
    PreparationOut,
    ScoreOut,
    SkillRef,
    SubmitIn,
)
from app.modules.gestion_evaluateur_interne import repository as ie_repo
from app.services import audit, scheduling
from app.services.notify import notify
from app.services.workflow.engine import (
    mark_application_evaluated,
    mark_evaluation_submitted,
    move_interview,
    withdraw_interview_assignment,
)

EVALUABLE = ("invited", "confirmed", "held")
WITHDRAWABLE = ("proposed", "invited", "confirmed", "to_reschedule")


def _scope(me: User) -> Scope:
    return Scope(user_id=me.id, role=me.role)


def _mine(me: User):
    return repo.mine(_scope(me))


def _assigned(db: Session, iv: Interview, me: User) -> bool:
    return (
        db.scalar(
            select(InterviewAssignment.id)
            .where(
                InterviewAssignment.interview_id == iv.id,
                InterviewAssignment.assessor_id == me.id,
                InterviewAssignment.status == "active",
            )
            .limit(1)
        )
        is not None
    )


def _my_evaluation(db: Session, iv: Interview, me: User) -> Evaluation | None:
    return db.scalar(
        select(Evaluation).where(Evaluation.interview_id == iv.id, Evaluation.assessor_id == me.id)
    )


def _interview(db: Session, me: User, public_id: str, lock: bool = False) -> Interview:
    """Scoped in SQL: an interview outside my scope does not exist for me (404)."""
    stmt = select(Interview).where(Interview.public_id == public_id, repo.visible(_scope(me)))
    if lock:
        stmt = stmt.with_for_update(of=Interview)
    iv = db.scalar(stmt)
    if iv is None:
        raise not_found("Interview not found")
    return iv


def _my_skills(db: Session, iv_ids: list[int], me: User) -> dict[int, list[Skill]]:
    out: dict[int, list[Skill]] = defaultdict(list)
    if not iv_ids:
        return out
    for iv_id, skill in db.execute(
        select(InterviewAssignment.interview_id, Skill)
        .join(Skill, Skill.id == InterviewAssignment.skill_id)
        .where(
            InterviewAssignment.interview_id.in_(iv_ids),
            InterviewAssignment.assessor_id == me.id,
            InterviewAssignment.status == "active",
        )
        .order_by(InterviewAssignment.id)
    ):
        out[iv_id].append(skill)
    return out


def _cards(db: Session, me: User, ivs: list[Interview]) -> list[MyInterviewOut]:
    ids = [iv.id for iv in ivs]
    if not ids:
        return []
    ctx = ie_repo.interview_context(db, ids)
    skills = _my_skills(db, ids, me)
    evs = dict(
        db.execute(
            select(Evaluation.interview_id, Evaluation.status).where(
                Evaluation.interview_id.in_(ids), Evaluation.assessor_id == me.id
            )
        ).all()
    )
    return [
        MyInterviewOut(
            id=iv.public_id,
            candidate_name=ctx[iv.id][2],
            job_title=ctx[iv.id][4],
            type=iv.type,
            status=iv.status,
            starts_at=iv.starts_at,
            ends_at=iv.ends_at,
            location=iv.location,
            my_skills=[SkillRef(id=s.public_id, label=s.label) for s in skills[iv.id]],
            my_evaluation_status=evs.get(iv.id, "none"),
        )
        for iv in ivs
    ]


def list_my_interviews(db: Session, me: User, page: Page, when: str, sort: str) -> MyInterviewPage:
    now = utcnow()
    stmt = select(Interview).where(_mine(me), Interview.status != "cancelled")
    if when == "upcoming":
        stmt = stmt.where(Interview.ends_at >= now)
    elif when == "past":
        stmt = stmt.where(Interview.ends_at < now)
    order = Interview.starts_at.desc() if sort == "-starts_at" else Interview.starts_at.asc()
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.scalars(stmt.order_by(order, Interview.id).offset(page.offset).limit(page.page_size))
    )
    return MyInterviewPage(
        items=_cards(db, me, rows), page=page.page, page_size=page.page_size, total=total
    )


# ---- preparation and CV ----


def _cv_open(db: Session, iv: Interview, me: User) -> bool:
    """CV access: active assignment, and only until my evaluation is submitted."""
    if not _assigned(db, iv, me):
        return False
    ev = _my_evaluation(db, iv, me)
    return ev is None or ev.status != "submitted"


def _latest_cv(db: Session, application_id: int) -> CandidateDocument | None:
    return db.scalar(
        select(CandidateDocument)
        .where(
            CandidateDocument.application_id == application_id, CandidateDocument.doc_type == "cv"
        )
        .order_by(CandidateDocument.uploaded_at.desc(), CandidateDocument.id.desc())
        .limit(1)
    )


def _profile(db: Session, application_id: int, doc: CandidateDocument | None) -> CvProfile | None:
    if doc is None:
        return None
    return db.scalar(
        select(CvProfile).where(
            CvProfile.application_id == application_id, CvProfile.document_id == doc.id
        )
    )


def preparation(db: Session, me: User, public_id: str) -> PreparationOut:
    iv = _interview(db, me, public_id)
    app = db.get(Application, iv.application_id)
    cand = db.get(Candidate, app.candidate_id)
    posting = db.get(JobPosting, app.posting_id)
    req = db.get(RecruitmentRequest, posting.request_id)
    doc = _latest_cv(db, app.id)
    open_ = _cv_open(db, iv, me)
    summary = None
    if open_:
        prof = _profile(db, app.id, doc)
        summary = CandidateSummary(
            full_name=cand.full_name,
            skills=list(prof.skills) if prof else [],
            technologies=list(prof.technologies) if prof else [],
            languages=list(prof.languages) if prof else [],
            estimated_experience_months=prof.estimated_experience_months if prof else None,
            education=[e.qualification for e in prof.education] if prof else [],
            experiences=[f"{x.title} ({x.organization or '?'})" for x in prof.experiences]
            if prof
            else [],
        )
    req_skills = db.scalars(
        select(RequestSkill).where(RequestSkill.request_id == req.id).order_by(RequestSkill.id)
    )
    return PreparationOut(
        interview=_cards(db, me, [iv])[0],
        candidate=summary,
        cv_available=open_ and doc is not None,
        cv_url=f"/assessor/interviews/{iv.public_id}/cv" if open_ and doc is not None else None,
        offer=OfferRequirements(
            title=posting.title,
            responsibilities=posting.responsibilities,
            qualifications=posting.qualifications,
            work_location=posting.work_location,
            required_skills=[
                {"name": s.name, "category": s.category, "level": s.level, "years": s.years}
                for s in req_skills
            ],
        ),
    )


def cv(db: Session, me: User, public_id: str) -> CvOut:
    iv = _interview(db, me, public_id)
    if not _cv_open(db, iv, me):
        raise forbidden("cv_access_ended", "CV access ends once your evaluation is submitted")
    doc = _latest_cv(db, iv.application_id)
    if doc is None:
        raise not_found("No CV for this application")
    prof = _profile(db, iv.application_id, doc)
    profile = None
    if prof is not None:
        profile = {
            "document_language": prof.document_language,
            "skills": prof.skills,
            "technologies": prof.technologies,
            "certifications": prof.certifications,
            "languages": prof.languages,
            "estimated_experience_months": prof.estimated_experience_months,
            "stated_seniority": prof.stated_seniority,
            "education": [
                {
                    "qualification": e.qualification,
                    "institution": e.institution,
                    "graduation_year": e.graduation_year,
                }
                for e in prof.education
            ],
            "experiences": [
                {
                    "kind": x.kind,
                    "title": x.title,
                    "organization": x.organization,
                    "start": x.start_date,
                    "end": x.end_date,
                    "responsibilities": x.responsibilities,
                    "technologies": x.technologies,
                }
                for x in prof.experiences
            ],
            "projects": [
                {
                    "name": p.name,
                    "kind": p.kind,
                    "description": p.description,
                    "technologies": p.technologies,
                }
                for p in prof.projects
            ],
        }
    audit.record(
        db,
        actor_id=me.id,
        action="cv_viewed",
        entity_type="document",
        entity_id=doc.public_id,
        after={"interview": iv.public_id},
    )
    return CvOut(
        document_id=doc.public_id,
        original_filename=doc.original_filename,
        content_type=doc.content_type,
        size_bytes=doc.size_bytes,
        uploaded_at=doc.uploaded_at,
        profile=profile,
    )


# ---- evaluation ----


def _evaluation_out(db: Session, iv: Interview, me: User, ev: Evaluation | None) -> EvaluationOut:
    skills = _my_skills(db, [iv.id], me)[iv.id]
    by_skill = {s.skill_id: s for s in (ev.scores if ev else [])}
    if ev is not None:  # also show skills scored earlier (e.g. after a replacement)
        known = {s.id for s in skills}
        extra = [sid for sid in by_skill if sid not in known]
        if extra:
            skills += list(db.scalars(select(Skill).where(Skill.id.in_(extra))))
    return EvaluationOut(
        id=ev.public_id if ev else None,
        status=ev.status if ev else "none",
        general_assessment=ev.general_assessment if ev else None,
        recommendation=ev.recommendation if ev else None,
        score=ev.score if ev else None,
        submitted_at=ev.submitted_at if ev else None,
        updated_at=ev.updated_at if ev else None,
        read_only=bool(ev and ev.status == "submitted"),
        version=ev.version if ev else 0,
        scores=[
            ScoreOut(
                skill_id=s.public_id,
                skill_label=s.label,
                score=by_skill[s.id].score if s.id in by_skill else None,
                observation=by_skill[s.id].observation if s.id in by_skill else None,
            )
            for s in skills
        ],
    )


def get_evaluation(db: Session, me: User, public_id: str) -> EvaluationOut:
    iv = _interview(db, me, public_id)
    return _evaluation_out(db, iv, me, _my_evaluation(db, iv, me))


def _editable(db: Session, iv: Interview, me: User, version: int) -> Evaluation | None:
    if not _assigned(db, iv, me):
        raise forbidden("not_assigned", "This interview is not assigned to you")
    ev = _my_evaluation(db, iv, me)
    if ev is not None and ev.status == "submitted":
        raise conflict("evaluation_submitted", "This evaluation is submitted and read-only")
    if (ev.version if ev else 0) != version:
        raise conflict("stale_version", "The evaluation was modified elsewhere (another tab?)")
    if iv.status not in EVALUABLE:
        raise conflict("invalid_status", "This interview cannot be evaluated in its current status")
    return ev


def save_draft(db: Session, me: User, public_id: str, data: EvaluationDraftIn) -> EvaluationOut:
    """Autosave: partial content is fine, nothing is validated for completeness here."""
    iv = _interview(db, me, public_id, lock=True)
    ev = _editable(db, iv, me, data.version)
    my_skills = {s.public_id: s for s in _my_skills(db, [iv.id], me)[iv.id]}
    for i, s in enumerate(data.scores):
        if s.skill_id not in my_skills:
            raise AppError(
                422,
                "validation_error",
                "Invalid request",
                [{"path": f"body.scores.{i}.skill_id", "code": "not_your_skill"}],
            )
    if ev is None:
        ev = Evaluation(interview_id=iv.id, assessor_id=me.id, status="draft")
        db.add(ev)
        db.flush()
        audit.record(
            db,
            actor_id=me.id,
            action="evaluation_started",
            entity_type="evaluation",
            entity_id=ev.public_id,
            after={"interview": iv.public_id},
        )
    else:
        ev.version += 1
    if "general_assessment" in data.model_fields_set:
        ev.general_assessment = data.general_assessment or None
    if "recommendation" in data.model_fields_set:
        ev.recommendation = data.recommendation
    existing = {s.skill_id: s for s in ev.scores}
    for s in data.scores:
        skill = my_skills[s.skill_id]
        row = existing.get(skill.id)
        if row is None:
            row = EvaluationScore(skill_id=skill.id)
            ev.scores.append(row)
        if "score" in s.model_fields_set:
            row.score = s.score
        if "observation" in s.model_fields_set:
            row.observation = s.observation or None
    db.flush()
    db.refresh(ev)
    return _evaluation_out(db, iv, me, ev)


def submit(db: Session, me: User, public_id: str, data: SubmitIn) -> EvaluationOut:
    iv = _interview(db, me, public_id, lock=True)
    ev = _editable(db, iv, me, data.version)
    if iv.starts_at > utcnow():
        raise conflict(
            "interview_not_started",
            "The evaluation can be submitted once the interview has started",
        )
    skills = _my_skills(db, [iv.id], me)[iv.id]
    by_skill = {s.skill_id: s for s in (ev.scores if ev else [])}
    missing = []
    for s in skills:
        row = by_skill.get(s.id)
        if row is None or row.score is None:
            missing.append({"path": f"scores.{s.public_id}.score", "code": "required"})
        if row is None or not (row.observation or "").strip():
            missing.append({"path": f"scores.{s.public_id}.observation", "code": "required"})
    if ev is None or missing:
        raise AppError(
            422,
            "incomplete_evaluation",
            "Every skill needs a note and an observation before submission",
            missing or [{"path": "scores", "code": "required"}],
        )
    notes = [Decimal(by_skill[s.id].score) for s in skills]
    ev.score = (sum(notes) / len(notes)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    mark_evaluation_submitted(ev, utcnow())
    db.flush()
    audit.record(
        db,
        actor_id=me.id,
        action="evaluation_submitted",
        entity_type="evaluation",
        entity_id=ev.public_id,
        after={
            "interview": iv.public_id,
            "score": str(ev.score),
            "recommendation": ev.recommendation,
        },
    )
    _after_submission(db, iv, me)
    db.refresh(ev)
    return _evaluation_out(db, iv, me, ev)


def _after_submission(db: Session, iv: Interview, me: User) -> None:
    """Interview held -> evaluated when every active assessor submitted; application evaluated
    when all of its (non-cancelled) interviews are evaluated."""
    if iv.status in ("invited", "confirmed"):
        move_interview(db, iv, "held", me.id, "first_evaluation_submitted")
    active = set(
        db.scalars(
            select(InterviewAssignment.assessor_id).where(
                InterviewAssignment.interview_id == iv.id, InterviewAssignment.status == "active"
            )
        )
    )
    done = set(
        db.scalars(
            select(Evaluation.assessor_id).where(
                Evaluation.interview_id == iv.id, Evaluation.status == "submitted"
            )
        )
    )
    if active and active <= done and iv.status == "held":
        move_interview(db, iv, "evaluated", None, "all_evaluations_submitted")
        statuses = set(
            db.scalars(
                select(Interview.status).where(
                    Interview.application_id == iv.application_id, Interview.status != "cancelled"
                )
            )
        )
        if statuses == {"evaluated"}:
            mark_application_evaluated(db, db.get(Application, iv.application_id), None)
    db.flush()


# ---- withdrawal ----


def _withdraw_from(db: Session, iv: Interview, me: User, reason: str) -> None:
    rows = list(
        db.scalars(
            select(InterviewAssignment).where(
                InterviewAssignment.interview_id == iv.id,
                InterviewAssignment.assessor_id == me.id,
                InterviewAssignment.status == "active",
            )
        )
    )
    now = utcnow()
    for a in rows:
        withdraw_interview_assignment(a, reason, now)
    audit.record(
        db,
        actor_id=me.id,
        action="interview_assessor_withdrew",
        entity_type="interview",
        entity_id=iv.public_id,
        after={"assignments": [a.public_id for a in rows], "reason": reason},
    )
    if iv.status != "to_reschedule":
        move_interview(db, iv, "to_reschedule", me.id, "assessor_withdrew")
    notify(
        db,
        {iv.planned_by},
        "assessor_withdrew",
        "interview",
        iv.public_id,
        f"{me.full_name} s'est désisté : entretien à replanifier. Motif : {reason}"[:500],
    )


def withdraw(db: Session, me: User, public_id: str, reason: str) -> MyInterviewOut:
    iv = _interview(db, me, public_id, lock=True)
    if not _assigned(db, iv, me):
        raise not_found("Interview not found")
    if iv.starts_at <= utcnow():
        raise conflict("interview_not_in_future", "You can only withdraw from a future interview")
    if iv.status not in WITHDRAWABLE:
        raise conflict("invalid_status", "You cannot withdraw from this interview")
    card = _cards(db, me, [iv])[0]  # before: afterwards it is no longer mine
    _withdraw_from(db, iv, me, reason)
    db.flush()
    return card.model_copy(update={"status": iv.status, "my_skills": []})


def withdraw_period(db: Session, me: User, data: PeriodWithdrawIn) -> PeriodWithdrawOut:
    """Unavailable for a period: withdraw from my future interviews in it and remove it from my
    availability, so I am not suggested again for it."""
    ie_repo.lock_users(db, {me.id})
    now = utcnow()
    ivs = list(
        db.scalars(
            select(Interview)
            .where(
                _mine(me),
                Interview.status.in_(WITHDRAWABLE),
                Interview.starts_at > now,
                Interview.starts_at < data.ends_at,
                Interview.ends_at > data.starts_at,
            )
            .order_by(Interview.starts_at)
            .with_for_update()
        )
    )
    for iv in ivs:
        _withdraw_from(db, iv, me, data.reason)
    removed = _remove_period(db, me, data.starts_at, data.ends_at)
    audit.record(
        db,
        actor_id=me.id,
        action="assessor_period_withdrawal",
        entity_type="user",
        entity_id=me.public_id,
        after={
            "starts_at": data.starts_at.isoformat(),
            "ends_at": data.ends_at.isoformat(),
            "interviews": [iv.public_id for iv in ivs],
            "reason": data.reason,
        },
    )
    db.flush()
    return PeriodWithdrawOut(
        withdrawn_interviews=[iv.public_id for iv in ivs], availability_removed=removed
    )


def _remove_period(db: Session, me: User, start: datetime, end: datetime) -> bool:
    rows = list(
        db.scalars(
            select(Availability).where(
                Availability.user_id == me.id,
                Availability.starts_at < end,
                Availability.ends_at > start,
            )
        )
    )
    for a in rows:
        pieces = scheduling.subtract([(a.starts_at, a.ends_at)], start, end)
        db.delete(a)
        for s, e in pieces:
            db.add(Availability(user_id=me.id, starts_at=s, ends_at=e))
    return bool(rows)


# ---- availability ----


def _my_booked(db: Session, me: User, start: datetime, end: datetime):
    """My booked interviews (active assignment) overlapping [start, end)."""
    return ie_repo.busy_map(db, {me.id}, start, end).get(me.id, [])


def _avail_out(db: Session, me: User, rows: list[Availability]) -> list[AvailabilityOut]:
    out = []
    for a in rows:
        used = sum(
            1
            for s, e, _ in _my_booked(db, me, a.starts_at, a.ends_at)
            if a.starts_at <= s and e <= a.ends_at
        )
        out.append(
            AvailabilityOut(
                id=a.public_id, starts_at=a.starts_at, ends_at=a.ends_at, used_by_interviews=used
            )
        )
    return out


def list_availability(db: Session, me: User, date_from: datetime | None, date_to: datetime | None):
    stmt = select(Availability).where(Availability.user_id == me.id)
    stmt = stmt.where(Availability.ends_at > (date_from or utcnow()))
    if date_to:
        stmt = stmt.where(Availability.starts_at < date_to)
    return _avail_out(db, me, list(db.scalars(stmt.order_by(Availability.starts_at).limit(500))))


def _check_no_overlap(db: Session, me: User, data: AvailabilityIn, exclude_id: int | None = None):
    stmt = select(Availability.id).where(
        Availability.user_id == me.id,
        Availability.starts_at < data.ends_at,
        Availability.ends_at > data.starts_at,
    )
    if exclude_id is not None:
        stmt = stmt.where(Availability.id != exclude_id)
    if db.scalar(stmt.limit(1)):
        raise conflict("availability_overlap", "This slot overlaps one of your other slots")


def _check_still_covered(
    db: Session, me: User, old: Availability, new: tuple[datetime, datetime] | None
) -> None:
    """Interviews inside the old slot must still be covered once it is changed or removed."""
    others = [
        (a.starts_at, a.ends_at)
        for a in db.scalars(
            select(Availability).where(Availability.user_id == me.id, Availability.id != old.id)
        )
    ]
    if new:
        others.append(new)
    blocked = [
        pid
        for s, e, pid in _my_booked(db, me, old.starts_at, old.ends_at)
        if not scheduling.covers(others, s, e)
    ]
    if blocked:
        raise conflict(
            "availability_in_use",
            "This slot is used by an interview you are assigned to",
            [{"interview_id": pid} for pid in blocked],
        )


def _own_slot(db: Session, me: User, public_id: str) -> Availability:
    a = db.scalar(select(Availability).where(Availability.public_id == public_id))
    if a is None:
        raise not_found("Availability not found")
    if a.user_id != me.id:
        raise forbidden("not_yours", "This availability belongs to someone else")
    return a


def add_availability(db: Session, me: User, data: AvailabilityIn) -> AvailabilityOut:
    if data.ends_at <= utcnow():
        raise AppError(
            422,
            "validation_error",
            "Invalid request",
            [{"path": "body.ends_at", "code": "in_past"}],
        )
    ie_repo.lock_users(db, {me.id})
    _check_no_overlap(db, me, data)
    a = Availability(user_id=me.id, starts_at=data.starts_at, ends_at=data.ends_at)
    db.add(a)
    db.flush()
    return _avail_out(db, me, [a])[0]


def update_availability(
    db: Session, me: User, public_id: str, data: AvailabilityIn
) -> AvailabilityOut:
    ie_repo.lock_users(db, {me.id})
    a = _own_slot(db, me, public_id)
    _check_no_overlap(db, me, data, exclude_id=a.id)
    _check_still_covered(db, me, a, (data.starts_at, data.ends_at))
    a.starts_at, a.ends_at = data.starts_at, data.ends_at
    db.flush()
    return _avail_out(db, me, [a])[0]


def delete_availability(db: Session, me: User, public_id: str) -> None:
    ie_repo.lock_users(db, {me.id})
    a = _own_slot(db, me, public_id)
    _check_still_covered(db, me, a, None)
    db.delete(a)
    db.flush()
