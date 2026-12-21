from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.dependencies.pagination import Page
from app.models import Role, User


def list_users(
    db: Session, page: Page, role: Role | None, is_active: bool | None
) -> tuple[list[User], int]:
    stmt = select(User)
    if role is not None:
        stmt = stmt.where(User.role == role)
    if is_active is not None:
        stmt = stmt.where(User.is_active == is_active)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(User.full_name, User.id).offset(page.offset).limit(page.page_size)
    )
    return list(rows), total


def get_by_public_id(db: Session, public_id: str) -> User | None:
    return db.scalar(select(User).where(User.public_id == public_id))


def get_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email))


# ---- Assignments ----
from sqlalchemy import and_, or_  # noqa: E402

from app.dependencies.scope import Scope  # noqa: E402
from app.models import Assignment, RecruitmentRequest  # noqa: E402


def _assignment_query(scope: Scope):
    stmt = (
        select(Assignment, RecruitmentRequest.public_id, User.public_id)
        .join(RecruitmentRequest, RecruitmentRequest.id == Assignment.request_id)
        .join(User, User.id == Assignment.user_id)
    )
    if scope.role == Role.HR:
        return stmt
    return stmt.where(Assignment.user_id == scope.user_id)  # everyone else: only their own


def list_assignments(db: Session, scope: Scope, page: Page, request_public_id, user_public_id):
    stmt = _assignment_query(scope)
    if request_public_id:
        stmt = stmt.where(RecruitmentRequest.public_id == request_public_id)
    if user_public_id:
        stmt = stmt.where(User.public_id == user_public_id)
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = db.execute(
        stmt.order_by(Assignment.id.desc()).offset(page.offset).limit(page.page_size)
    ).all()
    return rows, total


def get_assignment(db: Session, public_id: str):
    return db.execute(
        select(Assignment, RecruitmentRequest.public_id, User.public_id)
        .join(RecruitmentRequest, RecruitmentRequest.id == Assignment.request_id)
        .join(User, User.id == Assignment.user_id)
        .where(Assignment.public_id == public_id)
        .with_for_update(of=Assignment)
    ).first()


def overlapping_exists(db: Session, user_id, request_id, role, starts, ends) -> bool:
    conditions = [
        Assignment.user_id == user_id,
        Assignment.request_id == request_id,
        Assignment.role_in_request == role,
        or_(Assignment.ends_at.is_(None), Assignment.ends_at > starts),
    ]
    if ends is not None:
        conditions.append(Assignment.starts_at < ends)
    return bool(db.scalar(select(func.count()).select_from(Assignment).where(and_(*conditions))))
