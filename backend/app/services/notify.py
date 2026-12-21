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
