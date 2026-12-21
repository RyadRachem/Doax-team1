from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, conflict, not_found
from app.core.security import hash_password, random_token
from app.models import Role, User
from app.modules.gestion_rh import repository as repo
from app.modules.gestion_rh.schemas import UserCreate, UserUpdate
from app.services import audit


def _snapshot(u: User) -> dict:
    return {"role": u.role.value, "is_active": u.is_active, "full_name": u.full_name}


def create_user(db: Session, actor: User, data: UserCreate) -> tuple[User, str]:
    if repo.get_by_email(db, data.email):
        raise conflict("email_taken", "A user with this email already exists")
    temp = data.temporary_password or random_token(12)
    user = User(
        full_name=data.full_name.strip(),
        email=data.email,
        password_hash=hash_password(temp),
        role=data.role,
        must_change_password=True,
    )
    db.add(user)
    db.flush()
    audit.record(
        db,
        actor_id=actor.id,
        action="user_created",
        entity_type="user",
        entity_id=user.public_id,
        after=_snapshot(user),
    )
    return user, temp


def get_user(db: Session, public_id: str) -> User:
    user = repo.get_by_public_id(db, public_id)
    if user is None:
        raise not_found("User not found")
    return user


def update_user(db: Session, actor: User, public_id: str, data: UserUpdate) -> User:
    user = get_user(db, public_id)
    if data.version != user.version:
        raise conflict("stale_version", "The user was modified by someone else")
    if user.id == actor.id and (data.is_active is False or (data.role and data.role != Role.HR)):
        raise AppError(409, "self_lockout", "You cannot disable or demote yourself")
    before = _snapshot(user)
    if data.full_name is not None:
        user.full_name = data.full_name.strip()
    if data.role is not None:
        user.role = data.role
    if data.is_active is not None:
        user.is_active = data.is_active
    user.version += 1
    db.flush()
    audit.record(
        db,
        actor_id=actor.id,
        action="user_updated",
        entity_type="user",
        entity_id=user.public_id,
        before=before,
        after=_snapshot(user),
    )
    return user


# ---- Assignments ----
from app.core.errors import AppError as _AppError  # noqa: E402
from app.core.security import utcnow  # noqa: E402
from app.models import Assignment, RecruitmentRequest  # noqa: E402
from app.modules.gestion_rh.schemas import AssignmentCreate, AssignmentOut, AssignmentUpdate  # noqa: E402


def assignment_out(a: Assignment, request_public_id: str, user_public_id: str) -> AssignmentOut:
    now = utcnow()
    active = a.starts_at <= now and (a.ends_at is None or a.ends_at > now)
    return AssignmentOut(
        id=a.public_id,
        user_id=user_public_id,
        request_id=request_public_id,
        role_in_request=a.role_in_request,
        starts_at=a.starts_at,
        ends_at=a.ends_at,
        active=active,
        version=a.version,
    )


def create_assignment(db: Session, actor: User, data: AssignmentCreate) -> AssignmentOut:
    target = repo.get_by_public_id(db, data.user_id)
    req = db.scalar(
        select(RecruitmentRequest).where(RecruitmentRequest.public_id == data.request_id)
    )
    if target is None or req is None:
        raise not_found("User or request not found")
    if target.role.value != data.role_in_request or not target.is_active:
        raise _AppError(
            422,
            "validation_error",
            "Invalid request",
            [{"path": "body.user_id", "code": "role_mismatch_or_inactive"}],
        )
    if req.status != "approved":
        raise conflict("invalid_status", "Assignments are made on an approved request")
    starts = data.starts_at or utcnow()
    if data.ends_at is not None and data.ends_at <= starts:
        raise _AppError(
            422,
            "validation_error",
            "Invalid request",
            [{"path": "body.ends_at", "code": "end_before_start"}],
        )
    if repo.overlapping_exists(db, target.id, req.id, data.role_in_request, starts, data.ends_at):
        raise conflict("assignment_exists", "This user already has an assignment in that period")
    a = Assignment(
        user_id=target.id,
        request_id=req.id,
        role_in_request=data.role_in_request,
        starts_at=starts,
        ends_at=data.ends_at,
    )
    db.add(a)
    db.flush()
    db.refresh(a)
    audit.record(
        db,
        actor_id=actor.id,
        action="assignment_created",
        entity_type="assignment",
        entity_id=a.public_id,
        after={"user": target.public_id, "request": req.public_id, "role": data.role_in_request},
    )
    from app.services.notify import notify

    notify(
        db,
        {target.id},
        "assignment_created",
        "request",
        req.public_id,
        f"Vous êtes affecté(e) au recrutement « {req.title or req.public_id} ».",
    )
    return assignment_out(a, req.public_id, target.public_id)


def end_assignment(
    db: Session, actor: User, public_id: str, data: AssignmentUpdate
) -> AssignmentOut:
    row = repo.get_assignment(db, public_id)
    if row is None:
        raise not_found("Assignment not found")
    a, req_pid, user_pid = row
    if data.version != a.version:
        raise conflict("stale_version", "The assignment was modified by someone else")
    if data.ends_at <= a.starts_at:
        raise _AppError(
            422,
            "validation_error",
            "Invalid request",
            [{"path": "body.ends_at", "code": "end_before_start"}],
        )
    before = {"ends_at": a.ends_at.isoformat() if a.ends_at else None}
    a.ends_at = data.ends_at
    a.version += 1
    db.flush()
    db.refresh(a)
    audit.record(
        db,
        actor_id=actor.id,
        action="assignment_ended",
        entity_type="assignment",
        entity_id=a.public_id,
        before=before,
        after={"ends_at": data.ends_at.isoformat()},
    )
    return assignment_out(a, req_pid, user_pid)
