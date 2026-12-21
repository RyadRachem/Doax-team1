from typing import Any

from sqlalchemy.orm import Session

from app.core.context import ai_assisted_var, operation_key_var, request_id_var
from app.models import AuditLog, User

_MASKED_KEYS = {
    "email",
    "phone",
    "contact",
    "password",
    "password_hash",
    "token",
    "token_hash",
    "confirm_url",
    "reschedule_url",
}


def mask(value: Any) -> Any:
    """Contact data and secrets never reach the audit log."""
    if isinstance(value, dict):
        return {k: ("***" if k in _MASKED_KEYS else mask(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [mask(v) for v in value]
    return value


def mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    return f"{local[:1]}***@{domain}" if domain else "***"


def record(
    db: Session,
    *,
    actor_id: int | None,
    action: str,
    entity_type: str,
    entity_id: str | None = None,
    before: dict | None = None,
    after: dict | None = None,
) -> None:
    actor = db.get(User, actor_id) if actor_id is not None else None  # identity map, no query
    db.add(
        AuditLog(
            actor_id=actor_id,
            actor_role=actor.role.value if actor is not None else None,
            ai_assisted=ai_assisted_var.get(),
            operation_key=operation_key_var.get(),
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            before=mask(before) if before is not None else None,
            after=mask(after) if after is not None else None,
            request_id=request_id_var.get(),
        )
    )
