"""SQL scope of an assessor. Every interview query of this module filters through it.

An assessor reaches an interview only when both hold:
- an assignment to the interview's request in force (role assessor, ends_at not passed);
- an active row in interview_assignments (or, after a withdrawal, his own submitted evaluation).
Anything else does not exist for him (404).
"""

from sqlalchemy import and_, false, or_, select
from sqlalchemy.orm import aliased

from app.dependencies.scope import Scope
from app.models import Application, Evaluation, Interview, InterviewAssignment, JobPosting, Role
from app.modules.gestion_manager.repository import active_assignment


def _request_of_interview():
    return (
        select(JobPosting.request_id)
        .join(Application, Application.posting_id == JobPosting.id)
        .where(Application.id == Interview.application_id)
        .correlate(Interview)
        .scalar_subquery()
    )


def _assigned(scope: Scope):
    ia = aliased(InterviewAssignment)  # the outer query may join interview_assignments too
    return (
        select(ia.id)
        .where(
            ia.interview_id == Interview.id,
            ia.assessor_id == scope.user_id,
            ia.status == "active",
        )
        .correlate(Interview)
        .exists()
    )


def _submitted(scope: Scope):
    return (
        select(Evaluation.id)
        .where(
            Evaluation.interview_id == Interview.id,
            Evaluation.assessor_id == scope.user_id,
            Evaluation.status == "submitted",
        )
        .correlate(Interview)
        .exists()
    )


def mine(scope: Scope):
    """Interviews I am actively assigned to (I can act on them)."""
    if scope.role != Role.ASSESSOR:
        return false()
    return and_(active_assignment(scope, _request_of_interview(), Role.ASSESSOR), _assigned(scope))


def visible(scope: Scope):
    """Interviews I can read: mine, or one where my evaluation is already submitted."""
    if scope.role != Role.ASSESSOR:
        return false()
    return and_(
        active_assignment(scope, _request_of_interview(), Role.ASSESSOR),
        or_(_assigned(scope), _submitted(scope)),
    )
