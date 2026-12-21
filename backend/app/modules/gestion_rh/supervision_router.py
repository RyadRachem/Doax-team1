"""HR supervision: the audit log (append-only) and the e-mail delivery log."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import aliased

from app.core.errors import not_found
from app.dependencies.auth import get_current_user
from app.dependencies.db import DbSession
from app.dependencies.pagination import PageParams
from app.models import AuditLog, EmailLog, User
from app.services.permissions import require_permission

router = APIRouter(tags=["gestion_rh"], dependencies=[Depends(get_current_user)])

AuditReader = Annotated[User, Depends(require_permission("audit.read"))]
EmailReader = Annotated[User, Depends(require_permission("email_log.read"))]


class AuditOut(BaseModel):
    id: int
    at: datetime
    actor_id: str | None
    actor_role: str | None
    action: str
    entity_type: str
    entity_id: str | None
    before: dict | None
    after: dict | None
    request_id: str | None
    ai_assisted: bool
    operation_key: str | None


class AuditPage(BaseModel):
    items: list[AuditOut]
    total: int
    page: int
    page_size: int


@router.get("/audit-logs", response_model=AuditPage)
def audit_logs(
    _: AuditReader,
    db: DbSession,
    page: PageParams,
    entity_type: Annotated[str | None, Query(max_length=40)] = None,
    entity_id: Annotated[str | None, Query(max_length=40)] = None,
    actor_id: Annotated[str | None, Query(max_length=40)] = None,
    action: Annotated[str | None, Query(max_length=80)] = None,
    ai_assisted: bool | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
):
    """Newest first. Values were masked when written (passwords, tokens)."""
    actor = aliased(User)
    stmt = select(AuditLog, actor.public_id).outerjoin(actor, actor.id == AuditLog.actor_id)
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    if actor_id:
        stmt = stmt.where(actor.public_id == actor_id)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if ai_assisted is not None:
        stmt = stmt.where(AuditLog.ai_assisted.is_(ai_assisted))
    if since:
        stmt = stmt.where(AuditLog.at >= since)
    if until:
        stmt = stmt.where(AuditLog.at < until)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(
        stmt.order_by(AuditLog.at.desc(), AuditLog.id.desc())
        .offset(page.offset)
        .limit(page.page_size)
    ).all()
    return AuditPage(
        items=[
            AuditOut(
                id=a.id,
                at=a.at,
                actor_id=pid,
                actor_role=a.actor_role,
                action=a.action,
                entity_type=a.entity_type,
                entity_id=a.entity_id,
                before=a.before,
                after=a.after,
                request_id=a.request_id,
                ai_assisted=a.ai_assisted,
                operation_key=a.operation_key,
            )
            for a, pid in rows
        ],
        total=total,
        page=page.page,
        page_size=page.page_size,
    )


class EmailLogOut(BaseModel):
    id: int
    created_at: datetime
    purpose: str
    recipient: str
    status: str
    error: str | None
    attempt: int
    object_ref: str | None
    subject_user_id: str | None


class EmailLogPage(BaseModel):
    items: list[EmailLogOut]
    total: int
    counts: dict[str, int]
    page: int
    page_size: int


def _email_out(e: EmailLog, user_pid: str | None) -> EmailLogOut:
    return EmailLogOut(
        id=e.id,
        created_at=e.created_at,
        purpose=e.purpose,
        recipient=e.recipient,
        status=e.status,
        error=e.error,
        attempt=e.attempt,
        object_ref=e.object_ref,
        subject_user_id=user_pid,
    )


@router.get("/email-logs", response_model=EmailLogPage)
def email_logs(
    _: EmailReader,
    db: DbSession,
    page: PageParams,
    status: Literal["sent", "failed", "unknown"] | None = None,
    purpose: Annotated[str | None, Query(max_length=40)] = None,
    object_ref: Annotated[str | None, Query(max_length=40)] = None,
):
    """Every server-generated e-mail attempt (invitations, reminders, missing-items lists,
    acknowledgements). `failed` and `unknown` need a human look; `unknown` may have arrived and
    is never resent automatically."""
    user = aliased(User)
    stmt = select(EmailLog, user.public_id).outerjoin(user, user.id == EmailLog.subject_user_id)
    if status:
        stmt = stmt.where(EmailLog.status == status)
    if purpose:
        stmt = stmt.where(EmailLog.purpose == purpose)
    if object_ref:
        stmt = stmt.where(EmailLog.object_ref == object_ref)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    counts = dict(db.execute(select(EmailLog.status, func.count()).group_by(EmailLog.status)).all())
    rows = db.execute(
        stmt.order_by(EmailLog.created_at.desc(), EmailLog.id.desc())
        .offset(page.offset)
        .limit(page.page_size)
    ).all()
    return EmailLogPage(
        items=[_email_out(e, pid) for e, pid in rows],
        total=total,
        counts=counts,
        page=page.page,
        page_size=page.page_size,
    )


@router.get("/email-logs/{log_id}", response_model=EmailLogOut)
def email_log(log_id: int, _: EmailReader, db: DbSession):
    row = db.execute(
        select(EmailLog, User.public_id)
        .outerjoin(User, User.id == EmailLog.subject_user_id)
        .where(EmailLog.id == log_id)
    ).first()
    if row is None:
        raise not_found("E-mail log entry not found")
    return _email_out(*row)
