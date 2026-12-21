"""In-app notifications for the review cycles of stages 1-4 (request, posting, strategy).

Called by `engine.apply` after every transition, in the same transaction. The actor is never
notified of their own action.
"""

from sqlalchemy.orm import Session

from app.models import RecruitmentRequest, Role, User
from app.services.notify import active_role_ids, assigned_ids, notify

_LABEL = {"request": "La demande", "posting": "L'offre d'emploi", "strategy": "La stratégie"}
_VERB = {
    "submit": "a été soumise et attend votre examen",
    "approve": "a été approuvée",
    "return": "vous a été renvoyée pour correction",
    "reject": "a été rejetée",
    "cancel": "a été annulée",
    "close": "a été clôturée",
}
_PAST = {
    "submit": "submitted",
    "approve": "approved",
    "return": "returned",
    "reject": "rejected",
    "cancel": "cancelled",
    "close": "closed",
}


def _request_of(db: Session, entity: str, obj) -> RecruitmentRequest:
    return obj if entity == "request" else db.get(RecruitmentRequest, obj.request_id)


def recipients(db: Session, entity: str, action: str, req: RecruitmentRequest) -> set[int]:
    hr = lambda: active_role_ids(db, Role.HR)  # noqa: E731
    if entity == "request":
        if action == "submit":
            return hr()
        if action in ("approve", "return", "reject"):
            return {req.manager_id}
        if action in ("cancel", "close"):
            staff = assigned_ids(db, req.id, "recruiter", "internal_evaluator", "assessor")
            return {req.manager_id, *staff} | (hr() if action == "cancel" else set())
        return set()
    # posting and strategy: written by the recruiter, reviewed by HR
    if action == "submit":
        return hr()
    if action == "approve":
        return assigned_ids(db, req.id, "recruiter") | {req.manager_id}
    if action == "return":
        return assigned_ids(db, req.id, "recruiter")
    return set()


def on_transition(
    db: Session, entity: str, obj, action: str, actor: User, reason: str | None = None
) -> None:
    if entity not in _LABEL or action not in _VERB:
        return
    req = _request_of(db, entity, obj)
    users = recipients(db, entity, action, req) - {actor.id}
    if not users:
        return
    title = req.title or req.public_id
    message = f"{_LABEL[entity]} « {title} » {_VERB[action]}."
    if reason and action in ("return", "reject", "cancel"):
        message += f" Motif : {reason}"
    notify(db, users, f"{entity}_{_PAST[action]}", entity, obj.public_id, message[:500])
