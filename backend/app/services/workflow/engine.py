"""State machines as data. No status or stage is assigned anywhere else.

Each row: (entity, from_status, action, allowed_roles, guard) -> to_status [, stage].
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.core.errors import AppError, forbidden
from app.core.security import utcnow
from app.models import Role, StatusHistory, User
from app.services import audit
from app.services.events import StatusChangedEvent, on_status_changed
from app.services.hooks import after_commit

Guard = Callable[[Any, dict], None]


@dataclass(frozen=True)
class Transition:
    entity: str
    from_status: str
    action: str
    roles: frozenset[Role]
    to_status: str
    guard: Guard | None = None
    stage_to: int | None = None


def _roles(*r: Role) -> frozenset[Role]:
    return frozenset(r)


def check_request_complete(obj: Any, ctx: dict) -> None:
    from app.services.workflow.requests import request_missing_items

    missing = request_missing_items(obj)
    if missing:
        from app.services.missing import IncompleteSubmissionError

        raise IncompleteSubmissionError(missing)


REQUEST_TRANSITIONS: list[Transition] = [
    Transition(
        "request",
        "draft",
        "submit",
        _roles(Role.MANAGER),
        "submitted",
        check_request_complete,
        stage_to=2,
    ),
    Transition(
        "request",
        "returned",
        "submit",
        _roles(Role.MANAGER),
        "submitted",
        check_request_complete,
        stage_to=2,
    ),
    Transition("request", "submitted", "approve", _roles(Role.HR), "approved", stage_to=3),
    Transition("request", "submitted", "return", _roles(Role.HR), "returned", stage_to=1),
    Transition("request", "submitted", "reject", _roles(Role.HR), "rejected"),
    Transition("request", "approved", "close", _roles(Role.HR), "closed"),
]

TABLE: list[Transition] = [*REQUEST_TRANSITIONS]


def apply(
    db: Session,
    entity: str,
    obj: Any,
    action: str,
    actor: User,
    *,
    reason: str | None = None,
    ctx: dict | None = None,
) -> Transition:
    """Role first (403), then status (409), then the guard. Writes status history and audit."""
    candidates = [t for t in TABLE if t.entity == entity and t.action == action]
    if not candidates:
        raise ValueError(f"unknown action {entity}.{action}")
    if not any(actor.role in t.roles for t in candidates):
        raise forbidden("wrong_role", "Your role cannot perform this action")
    transition = next(
        (t for t in candidates if t.from_status == obj.status and actor.role in t.roles), None
    )
    if transition is None:
        raise AppError(
            409,
            "invalid_status",
            "This action is not allowed in the current status",
            [{"status": obj.status, "action": action}],
        )
    if transition.guard:
        transition.guard(obj, ctx or {})

    old = obj.status
    obj.status = transition.to_status
    if transition.stage_to is not None:
        obj.stage = transition.stage_to
    obj.version += 1
    db.add(
        StatusHistory(
            entity_type=entity,
            entity_id=obj.id,
            from_status=old,
            to_status=transition.to_status,
            actor_id=actor.id,
            reason=reason,
        )
    )
    audit.record(
        db,
        actor_id=actor.id,
        action=f"{entity}_{action}",
        entity_type=entity,
        entity_id=obj.public_id,
        before={"status": old},
        after={"status": transition.to_status, "stage": getattr(obj, "stage", None)},
    )
    event = StatusChangedEvent(
        entity_type=entity,
        public_id=obj.public_id,
        old_status=old,
        new_status=transition.to_status,
        actor=actor.public_id,
        timestamp=utcnow(),
    )
    after_commit(db, lambda: on_status_changed(event))
    return transition
