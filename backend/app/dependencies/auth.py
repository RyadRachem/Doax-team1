from typing import Annotated

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select

from app.core.errors import AppError, unauthorized
from app.core.security import decode_access_token
from app.dependencies.db import DbSession
from app.models import User

_bearer = HTTPBearer(auto_error=False)


def _authenticate(
    request: Request, creds: HTTPAuthorizationCredentials | None, db: DbSession
) -> User:
    if creds is None or creds.scheme.lower() != "bearer":
        raise unauthorized()
    try:
        claims = decode_access_token(creds.credentials)
    except jwt.PyJWTError:
        raise unauthorized("invalid_token", "Invalid or expired token") from None
    # Always reload: a disabled user or a changed role takes effect immediately.
    user = db.scalar(select(User).where(User.public_id == claims["sub"]))
    if user is None or not user.is_active or user.role.value != claims["role"]:
        raise unauthorized("invalid_token", "Invalid or expired token")
    request.state.user_id = user.public_id
    return user


def get_current_user_allow_pending(
    request: Request,
    db: DbSession,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)] = None,
) -> User:
    """Authenticated, even if the temporary password has not been changed yet."""
    return _authenticate(request, creds, db)


def get_current_user(
    user: Annotated[User, Depends(get_current_user_allow_pending)],
) -> User:
    if user.must_change_password:
        raise AppError(
            403, "password_change_required", "You must change your temporary password first"
        )
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
CurrentUserAllowPending = Annotated[User, Depends(get_current_user_allow_pending)]

# Used by the route-protection test.
AUTH_CALLABLES = {get_current_user, get_current_user_allow_pending}
