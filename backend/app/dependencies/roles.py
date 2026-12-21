from fastapi import Depends

from app.core.errors import forbidden
from app.dependencies.auth import get_current_user
from app.models import Role, User


def require_roles(*roles: Role):
    """Role check, run after authentication and before ownership/stage checks."""

    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise forbidden("wrong_role", "Your role cannot perform this action")
        return user

    return checker
