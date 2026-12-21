"""In-app notifications, written in the same transaction as the change they report."""

from sqlalchemy.orm import Session

from app.models import Notification


def notify(
    db: Session, user_ids: set[int] | list[int], kind: str, entity_type: str, ref: str, message: str
) -> None:
    for uid in sorted(set(user_ids)):
        db.add(
            Notification(
                user_id=uid, kind=kind, entity_type=entity_type, entity_ref=ref, message=message
            )
        )


def active_role_ids(db: Session, role) -> set[int]:
    from sqlalchemy import select

    from app.models import User

    return set(db.scalars(select(User.id).where(User.role == role, User.is_active.is_(True))))


def assigned_ids(db: Session, request_id: int, *roles: str) -> set[int]:
    """Users holding an assignment in force on the request, for the given roles."""
    from sqlalchemy import func, or_, select

    from app.models import Assignment

    return set(
        db.scalars(
            select(Assignment.user_id).where(
                Assignment.request_id == request_id,
                Assignment.role_in_request.in_(roles),
                Assignment.starts_at <= func.now(),
                or_(Assignment.ends_at.is_(None), Assignment.ends_at > func.now()),
            )
        )
    )
