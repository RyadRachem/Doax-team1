from sqlalchemy import Select, and_, exists, false, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.dependencies.pagination import Page
from app.dependencies.scope import Scope
from app.models import (
    Assignment,
    RecruitmentRequest,
    RequestComment,
    RequestVersion,
    Role,
    StatusHistory,
    User,
)

SORTS = {
    "created_at": RecruitmentRequest.created_at.asc(),
    "-created_at": RecruitmentRequest.created_at.desc(),
    "updated_at": RecruitmentRequest.updated_at.asc(),
    "-updated_at": RecruitmentRequest.updated_at.desc(),
    "title": RecruitmentRequest.title.asc(),
    "start_date": RecruitmentRequest.start_date.asc(),
}


def active_assignment(scope: Scope, request_col, role: Role):
    """Assignment in force right now (R8). Evaluated by the database clock."""
    return exists().where(
        Assignment.request_id == request_col,
        Assignment.user_id == scope.user_id,
        Assignment.role_in_request == role.value,
        Assignment.starts_at <= func.now(),
        or_(Assignment.ends_at.is_(None), Assignment.ends_at > func.now()),
    )


def visible_requests(scope: Scope) -> Select:
    """Every query on requests starts here: the user's scope is applied in SQL."""
    stmt = select(RecruitmentRequest).options(
        selectinload(RecruitmentRequest.positions), selectinload(RecruitmentRequest.skills)
    )
    if scope.role == Role.MANAGER:
        return stmt.where(RecruitmentRequest.manager_id == scope.user_id)
    if scope.role == Role.HR:
        return stmt
    if scope.role in (Role.RECRUITER, Role.INTERNAL_EVALUATOR):
        return stmt.where(
            and_(
                RecruitmentRequest.status.in_(("approved", "closed")),
                active_assignment(scope, RecruitmentRequest.id, scope.role),
            )
        )
    return stmt.where(false())


def get_visible(db: Session, scope: Scope, public_id: str, lock: bool = False):
    stmt = visible_requests(scope).where(RecruitmentRequest.public_id == public_id)
    if lock:
        stmt = stmt.with_for_update(of=RecruitmentRequest)
    return db.scalar(stmt)


def list_visible(
    db: Session,
    scope: Scope,
    page: Page,
    status: str | None,
    stage: int | None,
    sort: str,
) -> tuple[list[RecruitmentRequest], int]:
    stmt = visible_requests(scope)
    if status:
        stmt = stmt.where(RecruitmentRequest.status == status)
    if stage:
        stmt = stmt.where(RecruitmentRequest.stage == stage)
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = db.scalars(
        stmt.order_by(SORTS[sort], RecruitmentRequest.id).offset(page.offset).limit(page.page_size)
    )
    return list(rows), total


def list_comments(db: Session, request_id: int):
    return db.execute(
        select(RequestComment, User)
        .join(User, User.id == RequestComment.author_id)
        .where(RequestComment.request_id == request_id)
        .order_by(RequestComment.created_at, RequestComment.id)
    ).all()


def list_versions(db: Session, request_id: int):
    return db.execute(
        select(RequestVersion, User)
        .join(User, User.id == RequestVersion.author_id)
        .where(RequestVersion.request_id == request_id)
        .order_by(RequestVersion.version_no)
    ).all()


def list_history(db: Session, request_id: int):
    return db.execute(
        select(StatusHistory, User.public_id)
        .outerjoin(User, User.id == StatusHistory.actor_id)
        .where(StatusHistory.entity_type == "request", StatusHistory.entity_id == request_id)
        .order_by(StatusHistory.at, StatusHistory.id)
    ).all()
