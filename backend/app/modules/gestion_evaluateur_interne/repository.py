"""SQL for stage 7. The internal evaluator's scope is applied in SQL (requests assigned to him)."""

from collections import defaultdict
from datetime import datetime

from sqlalchemy import Select, and_, exists, false, func, select
from sqlalchemy.orm import Session

from app.dependencies.scope import Scope
from app.models import (
    BOOKED_STATUSES,
    HOLDING_RESPONSES,
    Application,
    Assignment,
    Availability,
    Candidate,
    Evaluation,
    Interview,
    InterviewAssignment,
    JobPosting,
    RecruitmentRequest,
    Role,
    Skill,
    Unavailability,
    User,
    UserSkill,
)
from app.modules.gestion_manager.repository import active_assignment
from app.services import scheduling


def _scoped(stmt: Select, scope: Scope) -> Select:
    if scope.role == Role.INTERNAL_EVALUATOR:
        return stmt.where(
            RecruitmentRequest.status.in_(("approved", "closed")),
            active_assignment(scope, RecruitmentRequest.id, Role.INTERNAL_EVALUATOR),
        )
    return stmt.where(false())


def visible_applications(scope: Scope) -> Select:
    stmt = (
        select(Application, Candidate, JobPosting, RecruitmentRequest)
        .join(Candidate, Candidate.id == Application.candidate_id)
        .join(JobPosting, JobPosting.id == Application.posting_id)
        .join(RecruitmentRequest, RecruitmentRequest.id == JobPosting.request_id)
    )
    return _scoped(stmt, scope)


def visible_interviews(scope: Scope) -> Select:
    stmt = (
        select(Interview)
        .join(Application, Application.id == Interview.application_id)
        .join(Candidate, Candidate.id == Application.candidate_id)
        .join(JobPosting, JobPosting.id == Application.posting_id)
        .join(RecruitmentRequest, RecruitmentRequest.id == JobPosting.request_id)
    )
    return _scoped(stmt, scope)


def get_application(db: Session, scope: Scope, public_id: str, lock: bool = False):
    stmt = visible_applications(scope).where(Application.public_id == public_id)
    if lock:
        stmt = stmt.with_for_update(of=Application)
    return db.execute(stmt).first()


def get_interview(db: Session, scope: Scope, public_id: str, lock: bool = False):
    stmt = visible_interviews(scope).where(Interview.public_id == public_id)
    if lock:
        stmt = stmt.with_for_update(of=Interview)
    return db.scalar(stmt)


def booked_interview_exists(application_col):
    return exists().where(
        Interview.application_id == application_col, Interview.status.in_(BOOKED_STATUSES)
    )


# ---- facts for the scheduling rules ----


def lock_users(db: Session, user_ids: set[int]) -> None:
    """Serializes concurrent planning on the same assessors (no double booking)."""
    if user_ids:
        db.execute(select(User.id).where(User.id.in_(user_ids)).order_by(User.id).with_for_update())


def lock_for_planning(
    db: Session, user_ids: set[int], application_id: int, candidate_id: int
) -> None:
    """One lock order everywhere, so two planners never wait on each other in a cycle:
    assessor users by ascending id, then the application, then the candidate."""
    lock_users(db, user_ids)
    db.execute(select(Application.id).where(Application.id == application_id).with_for_update())
    db.execute(select(Candidate.id).where(Candidate.id == candidate_id).with_for_update())


def ensure_assessor_access(db: Session, request_id: int, user_ids: set[int]) -> list[int]:
    """Assessors reach interviews through a request assignment (R8). Staffing an interview gives
    one to each assessor who has none in force. Returns the users that got one."""
    have = set(
        db.scalars(
            select(Assignment.user_id).where(
                Assignment.request_id == request_id,
                Assignment.user_id.in_(user_ids),
                Assignment.role_in_request == Role.ASSESSOR.value,
                Assignment.starts_at <= func.now(),
                (Assignment.ends_at.is_(None)) | (Assignment.ends_at > func.now()),
            )
        )
    )
    created = sorted(set(user_ids) - have)
    for uid in created:
        db.add(Assignment(user_id=uid, request_id=request_id, role_in_request="assessor"))
    return created


def unavailability_map(
    db: Session, user_ids: set[int], start: datetime, end: datetime
) -> dict[int, list[tuple[datetime, datetime]]]:
    out: dict[int, list[tuple[datetime, datetime]]] = defaultdict(list)
    if not user_ids:
        return out
    rows = db.execute(
        select(Unavailability.user_id, Unavailability.starts_at, Unavailability.ends_at).where(
            Unavailability.user_id.in_(user_ids),
            Unavailability.starts_at < end,
            Unavailability.ends_at > start,
        )
    )
    for uid, s, e in rows:
        out[uid].append((s, e))
    return out


def busy_blocks(db: Session, user_id: int, start: datetime, end: datetime) -> list[tuple]:
    """(start, end, status) of an assessor's interviews holding a slot. No candidate data."""
    rows = db.execute(
        select(Interview.starts_at, Interview.ends_at, Interview.status)
        .join(InterviewAssignment, InterviewAssignment.interview_id == Interview.id)
        .where(
            InterviewAssignment.assessor_id == user_id,
            InterviewAssignment.status == "active",
            InterviewAssignment.response.in_(HOLDING_RESPONSES),
            Interview.status.in_(BOOKED_STATUSES),
            Interview.starts_at < end,
            Interview.ends_at > start,
        )
        .distinct()
        .order_by(Interview.starts_at)
    )
    return [tuple(r) for r in rows]


def active_assessors(db: Session) -> list[User]:
    return list(
        db.scalars(
            select(User)
            .where(User.role == Role.ASSESSOR, User.is_active.is_(True))
            .order_by(User.full_name, User.id)
        )
    )


def skill_levels(db: Session, skill_id: int) -> dict[int, int]:
    rows = db.execute(
        select(UserSkill.user_id, UserSkill.level).where(UserSkill.skill_id == skill_id)
    )
    return {uid: level for uid, level in rows}


def availability_map(
    db: Session, user_ids: set[int], start: datetime, end: datetime
) -> dict[int, list[tuple[datetime, datetime]]]:
    out: dict[int, list[tuple[datetime, datetime]]] = defaultdict(list)
    if not user_ids:
        return out
    rows = db.execute(
        select(Availability.user_id, Availability.starts_at, Availability.ends_at).where(
            Availability.user_id.in_(user_ids),
            Availability.starts_at <= end,
            Availability.ends_at >= start,
        )
    )
    for uid, s, e in rows:
        out[uid].append((s, e))
    # An unavailability removes that period from the availability.
    for uid, periods in unavailability_map(db, user_ids, start, end).items():
        for s, e in periods:
            out[uid] = scheduling.subtract(out.get(uid, []), s, e)
    return out


def busy_map(
    db: Session,
    user_ids: set[int],
    start: datetime,
    end: datetime,
    exclude_interview_id: int | None = None,
) -> dict[int, list[tuple[datetime, datetime, str]]]:
    """Booked interviews of each assessor (active assignment) overlapping [start, end)."""
    out: dict[int, list[tuple[datetime, datetime, str]]] = defaultdict(list)
    if not user_ids:
        return out
    stmt = (
        select(
            InterviewAssignment.assessor_id,
            Interview.starts_at,
            Interview.ends_at,
            Interview.public_id,
        )
        .join(Interview, Interview.id == InterviewAssignment.interview_id)
        .where(
            InterviewAssignment.assessor_id.in_(user_ids),
            InterviewAssignment.status == "active",
            InterviewAssignment.response.in_(HOLDING_RESPONSES),
            Interview.status.in_(BOOKED_STATUSES),
            Interview.starts_at < end,
            Interview.ends_at > start,
        )
        .distinct()
    )
    if exclude_interview_id is not None:
        stmt = stmt.where(Interview.id != exclude_interview_id)
    for uid, s, e, pid in db.execute(stmt):
        out[uid].append((s, e, pid))
    return out


def candidate_busy(
    db: Session,
    candidate_id: int,
    start: datetime,
    end: datetime,
    exclude_interview_id: int | None = None,
) -> list[tuple[datetime, datetime, str]]:
    stmt = (
        select(Interview.starts_at, Interview.ends_at, Interview.public_id)
        .join(Application, Application.id == Interview.application_id)
        .where(
            Application.candidate_id == candidate_id,
            Interview.status.in_(BOOKED_STATUSES),
            Interview.starts_at < end,
            Interview.ends_at > start,
        )
    )
    if exclude_interview_id is not None:
        stmt = stmt.where(Interview.id != exclude_interview_id)
    return [(s, e, pid) for s, e, pid in db.execute(stmt)]


def interview_counts(
    db: Session, user_ids: set[int], start: datetime, end: datetime | None = None
) -> dict[int, int]:
    """Number of distinct booked interviews per assessor starting in [start, end)."""
    if not user_ids:
        return {}
    conds = [
        InterviewAssignment.assessor_id.in_(user_ids),
        InterviewAssignment.status == "active",
        Interview.status.in_(BOOKED_STATUSES),
        Interview.starts_at >= start,
    ]
    if end is not None:
        conds.append(Interview.starts_at < end)
    rows = db.execute(
        select(InterviewAssignment.assessor_id, func.count(func.distinct(Interview.id)))
        .join(Interview, Interview.id == InterviewAssignment.interview_id)
        .where(and_(*conds))
        .group_by(InterviewAssignment.assessor_id)
    )
    return {uid: n for uid, n in rows}


# ---- descriptions ----


def interview_context(db: Session, interview_ids: list[int]) -> dict[int, tuple]:
    rows = db.execute(
        select(
            Interview.id,
            Application.public_id,
            Candidate.public_id,
            Candidate.full_name,
            RecruitmentRequest.public_id,
            JobPosting.title,
        )
        .join(Application, Application.id == Interview.application_id)
        .join(Candidate, Candidate.id == Application.candidate_id)
        .join(JobPosting, JobPosting.id == Application.posting_id)
        .join(RecruitmentRequest, RecruitmentRequest.id == JobPosting.request_id)
        .where(Interview.id.in_(interview_ids))
    )
    return {r[0]: r[1:] for r in rows}


def interview_assignments(db: Session, interview_ids: list[int]):
    return db.execute(
        select(InterviewAssignment, Skill, User)
        .join(Skill, Skill.id == InterviewAssignment.skill_id)
        .join(User, User.id == InterviewAssignment.assessor_id)
        .where(InterviewAssignment.interview_id.in_(interview_ids))
        .order_by(InterviewAssignment.interview_id, InterviewAssignment.id)
    ).all()


def submitted_pairs(db: Session, interview_ids: list[int]) -> set[tuple[int, int]]:
    rows = db.execute(
        select(Evaluation.interview_id, Evaluation.assessor_id).where(
            Evaluation.interview_id.in_(interview_ids), Evaluation.status == "submitted"
        )
    )
    return {(i, a) for i, a in rows}
