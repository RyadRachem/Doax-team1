"""In-app notifications of the current user (D27). Every role; a user only ever sees their own."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select, update

from app.core.errors import not_found
from app.core.security import utcnow
from app.dependencies.auth import get_current_user
from app.dependencies.db import DbSession
from app.dependencies.pagination import PageParams
from app.models import Notification, User
from app.services.permissions import require_permission

Me = Annotated[User, Depends(require_permission("notification.own"))]

router = APIRouter(
    prefix="/notifications",
    tags=["notifications"],
    dependencies=[Depends(get_current_user)],
)


class NotificationOut(BaseModel):
    id: str
    kind: str
    entity_type: str
    entity_id: str
    message: str
    read_at: datetime | None
    created_at: datetime


class NotificationPage(BaseModel):
    items: list[NotificationOut]
    total: int
    unread: int
    page: int
    page_size: int


class UnreadOut(BaseModel):
    unread: int


class MarkedOut(BaseModel):
    marked: int


def _out(n: Notification) -> NotificationOut:
    return NotificationOut(
        id=n.public_id,
        kind=n.kind,
        entity_type=n.entity_type,
        entity_id=n.entity_ref,
        message=n.message,
        read_at=n.read_at,
        created_at=n.created_at,
    )


def _unread(db, user_id: int) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == user_id, Notification.read_at.is_(None))
        )
        or 0
    )


@router.get("", response_model=NotificationPage)
def list_notifications(
    me: Me,
    db: DbSession,
    page: PageParams,
    unread_only: Annotated[bool, Query()] = False,
):
    stmt = select(Notification).where(Notification.user_id == me.id)
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(Notification.created_at.desc(), Notification.id.desc())
        .offset(page.offset)
        .limit(page.page_size)
    )
    return NotificationPage(
        items=[_out(n) for n in rows],
        total=total,
        unread=_unread(db, me.id),
        page=page.page,
        page_size=page.page_size,
    )


@router.get("/unread-count", response_model=UnreadOut)
def unread_count(me: Me, db: DbSession):
    return UnreadOut(unread=_unread(db, me.id))


@router.post("/read-all", response_model=MarkedOut)
def mark_all_read(me: Me, db: DbSession):
    result = db.execute(
        update(Notification)
        .where(Notification.user_id == me.id, Notification.read_at.is_(None))
        .values(read_at=utcnow())
    )
    return MarkedOut(marked=result.rowcount or 0)


@router.post("/{notification_id}/read", response_model=NotificationOut)
def mark_read(notification_id: str, me: Me, db: DbSession):
    n = db.scalar(
        select(Notification).where(
            Notification.public_id == notification_id, Notification.user_id == me.id
        )
    )
    if n is None:
        raise not_found("Notification not found")  # another user's: same answer
    if n.read_at is None:
        n.read_at = utcnow()
        db.flush()
    return _out(n)
