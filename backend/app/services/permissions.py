"""One place that says which role may do what (stage 7). Routers depend on `require_permission`.

Object-level checks (is this interview mine?) happen in the services, in SQL.
"""

from collections.abc import Callable

from fastapi import Depends

from app.core.errors import forbidden
from app.dependencies.auth import get_current_user
from app.models import Role, User

_IE = Role.INTERNAL_EVALUATOR
_AS = Role.ASSESSOR

PERMISSIONS: dict[str, frozenset[Role]] = {
    # Internal evaluator
    "evaluation.dashboard": frozenset({_IE}),
    "interview.plan": frozenset({_IE}),
    "interview.read": frozenset({_IE}),
    "interview.modify": frozenset({_IE}),
    "interview.replan": frozenset({_IE}),
    "evaluation.remind": frozenset({_IE}),
    "assessor.directory": frozenset({_IE}),
    "assessor.edit_skills": frozenset({_IE}),
    "skill.manage": frozenset({_IE}),
    "skill.read": frozenset({_IE, _AS}),
    "interview.propose": frozenset({_IE}),
    "assessor.calendar_view": frozenset({_IE}),  # busy blocks only
    "assessor.find_available": frozenset({_IE}),
    "reschedule_request.read": frozenset({_IE}),
    "reschedule_request.resolve": frozenset({_IE}),
    "candidate_message.send": frozenset({_IE}),
    "candidate_message.read": frozenset({_IE}),
    "candidate_message.retry": frozenset({_IE}),
    # Assessor
    "assessor.my_interviews": frozenset({_AS}),
    "assessor.evaluate": frozenset({_AS}),
    "assessor.availability": frozenset({_AS}),
    "assessor.withdraw": frozenset({_AS}),
    "assessor.calendar": frozenset({_AS}),
    "assessor.respond": frozenset({_AS}),
    "assessor.unavailability": frozenset({_AS}),
}


def can(role: Role, action: str) -> bool:
    """True when the role may perform the action. Unknown actions are refused (fail closed)."""
    return role in PERMISSIONS.get(action, frozenset())


def require_permission(action: str) -> Callable[..., User]:
    if action not in PERMISSIONS:
        raise ValueError(f"unknown permission {action}")

    def checker(user: User = Depends(get_current_user)) -> User:
        if not can(user.role, action):
            raise forbidden("wrong_role", "Your role cannot perform this action")
        return user

    return checker
