"""One place that says which role may do what. Routers depend on `require_permission`.

Object-level checks (is this interview mine?) happen in the services, in SQL.
"""

from collections.abc import Callable

from fastapi import Depends

from app.core.errors import forbidden
from app.dependencies.auth import get_current_user
from app.models import Role, User

_IE = Role.INTERNAL_EVALUATOR
_AS = Role.ASSESSOR
_HR = Role.HR
_MG = Role.MANAGER
_RC = Role.RECRUITER
_ALL = frozenset(Role)

PERMISSIONS: dict[str, frozenset[Role]] = {
    # Phase 1: users
    "user.manage": frozenset({_HR}),
    # Phase 2: requests, review, assignments
    "request.author": frozenset({_MG}),  # create, edit, submit a request
    "request.read": frozenset({_MG, _HR, _RC, _IE}),  # list, read, versions, current grid
    "request.follow": frozenset({_MG, _HR}),  # tracking, comments
    # Evaluation grid: built by the assigned recruiter once HR approves (the manager keeps the
    # right to adjust it); the request scope limits a recruiter to the jobs assigned to them.
    "grid.write": frozenset({_MG, _RC}),
    "grid.versions": frozenset({_MG, _HR, _RC}),
    "request.review": frozenset({_HR}),
    "assignment.manage": frozenset({_HR}),
    # Phase 3: posting and search strategy
    "posting.write": frozenset({_RC}),  # posting and strategy: create, edit, submit, carry out
    "posting.read": frozenset({_MG, _HR, _RC}),
    "posting.review": frozenset({_HR}),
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
    "reminder.read": frozenset({_IE}),
    "reminder.cancel": frozenset({_IE}),
    "evaluation.complete_stage": frozenset({_IE}),
    # Stage 5: applications and documents (scope: HR all, manager own requests, recruiter
    # assigned requests)
    "application.read": frozenset({_HR, _MG, _RC}),
    "application.create": frozenset({_RC}),
    "application.classify": frozenset({_RC}),
    "application.withdraw": frozenset({_RC}),
    "document.upload": frozenset({_RC}),
    "document.download": frozenset({_HR, _MG, _RC}),
    # Stage 6: preselection and manager opinions
    "preselection.manage": frozenset({_RC}),
    "opinion.request": frozenset({_RC}),
    "opinion.read": frozenset({_HR, _MG, _RC}),
    "opinion.answer": frozenset({_MG}),
    # Stage 8: submitted evaluations, comparison, synthesis
    "evaluation.read_submitted": frozenset({_HR, _MG, _RC}),
    "synthesis.read": frozenset({_HR, _MG, _RC}),
    "synthesis.write": frozenset({_RC}),
    # Stage 9: final decision (HR and manager both validate), complementary evaluation, closing
    "decision.read": frozenset({_HR, _MG, _RC}),
    "decision.propose": frozenset({_HR, _MG}),
    "decision.validate": frozenset({_HR, _MG}),
    "complementary.request": frozenset({_HR, _MG}),
    "complementary.read": frozenset({_HR, _MG, _RC, _IE}),
    "request.close": frozenset({_HR}),
    "request.cancel": frozenset({_HR, _MG}),
    # Every role
    "notification.own": _ALL,
    "agent.access": _ALL,
    # HR supervision
    "audit.read": frozenset({_HR}),
    "email_log.read": frozenset({_HR}),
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
