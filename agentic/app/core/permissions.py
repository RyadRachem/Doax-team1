"""Who is calling. Until the backend's JWT is agreed, the caller is read from two dev headers."""

from enum import Enum

from fastapi import Header
from pydantic import BaseModel

from app.core.exceptions import PermissionDeniedError


class Role(str, Enum):
    manager = "manager"
    hr = "hr"
    recruiter = "recruiter"
    internal_evaluator = "internal_evaluator"
    assessor = "assessor"
    candidate = "candidate"


class UserContext(BaseModel):
    user_id: str
    role: Role
    token: str | None = None  # forwarded to the backend once real auth exists


def get_user_context(
    x_user_id: str = Header(..., description="Dev only: replaced by the JWT later"),
    x_user_role: Role = Header(..., description="Dev only: replaced by the JWT later"),
    authorization: str | None = Header(None),
) -> UserContext:
    token = authorization.removeprefix("Bearer ").strip() if authorization else None
    return UserContext(user_id=x_user_id, role=x_user_role, token=token)


def require_role(user: UserContext, *roles: Role) -> None:
    if user.role not in roles:
        raise PermissionDeniedError("Cette action n'est pas disponible pour votre rôle.")
