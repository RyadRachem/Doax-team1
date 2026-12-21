from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends

from app.dependencies.auth import get_current_user
from app.models import Role, User


@dataclass(frozen=True)
class Scope:
    """Who is asking. Passed to repository functions, which filter in SQL, never in Python."""

    user_id: int
    role: Role


def get_scope(user: Annotated[User, Depends(get_current_user)]) -> Scope:
    return Scope(user_id=user.id, role=user.role)


CurrentScope = Annotated[Scope, Depends(get_scope)]
