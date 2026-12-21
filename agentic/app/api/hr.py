"""What HR receives. In mock mode this stands in for the backend's endpoint, so the frontend can build HR's screen now."""

from fastapi import APIRouter, Depends, Request

from app.core.permissions import Role, UserContext, get_user_context, require_role
from app.schemas.recruitment import SubmittedRequest
from app.tools.backend_client import BackendClient

router = APIRouter(prefix="/hr/hiring-requests", tags=["HR view (mock until backend is ready)"])


def get_backend(request: Request) -> BackendClient:
    return request.app.state.backend


def hr_only(user: UserContext = Depends(get_user_context)) -> UserContext:
    require_role(user, Role.hr)
    return user


@router.get("", response_model=list[SubmittedRequest])
def list_requests(user: UserContext = Depends(hr_only), backend: BackendClient = Depends(get_backend)):
    return backend.list_hiring_requests(user)


@router.get("/{request_id}", response_model=SubmittedRequest)
def get_request(request_id: str, user: UserContext = Depends(hr_only), backend: BackendClient = Depends(get_backend)):
    """The request, the plain-code checks (review) and what the research found (briefing)."""
    return backend.get_hiring_request(user, request_id)
