"""What a user may see. Applied in code on every read, whatever the model asks for (spec rules R8, R13)."""

from app.core.permissions import Role, UserContext
from app.manager.draft import normalize
from app.schemas.scheduling import Assessor, Interview
from app.tools.backend_client import BackendClient


def visible_interviews(user: UserContext, backend: BackendClient) -> list[Interview]:
    """Recruiters and evaluators: interviews of their recruitments. Assessors: only their own interviews."""
    interviews = backend.get_interviews(user)
    if user.role == Role.assessor:
        return [i for i in interviews if any(s.assessor_id == user.user_id for s in i.assessors)]
    if user.role in (Role.recruiter, Role.internal_evaluator):
        allowed = backend.get_assignments(user)
        return [i for i in interviews if i.recruitment_id in allowed]
    return []


def find_assessors_by_name(name: str, backend: BackendClient, user: UserContext) -> list[Assessor]:
    """Exact first name / id match first; otherwise names that start with what was typed."""
    wanted = normalize(name)
    assessors = backend.get_assessors(user)
    exact = [a for a in assessors if normalize(a.name) == wanted or a.assessor_id == name]
    if exact:
        return exact
    return [a for a in assessors if normalize(a.name).startswith(wanted)] if wanted else []
