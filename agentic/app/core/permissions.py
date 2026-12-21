"""Who is calling. Verified via Bearer token -> GET /auth/me (never from dev headers)."""

from enum import Enum
from hashlib import sha256
from threading import Lock
from time import monotonic

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.core.config import get_settings
from app.core.exceptions import AuthenticationError, BackendUnavailableError, PermissionDeniedError
from app.roles.backend import BackendError, Identity, RoleBackend, _get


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
    token: str | None = None


_bearer = HTTPBearer(auto_error=False)
_IDENTITY_CACHE: dict[bytes, tuple[float, Identity]] = {}
_CACHE_LOCK = Lock()
_CACHE_TTL_SECONDS = 10.0


def clear_identity_cache() -> None:
    with _CACHE_LOCK:
        _IDENTITY_CACHE.clear()


def resolve_token(token: str, backend: RoleBackend) -> UserContext:
    if not isinstance(token, str) or not token.strip():
        raise AuthenticationError("Jeton d'authentification manquant.")
    digest = sha256(token.encode("utf-8")).digest()
    now = monotonic()
    with _CACHE_LOCK:
        cached = _IDENTITY_CACHE.get(digest)
        if cached and cached[0] > now:
            me = cached[1]
            return UserContext(user_id=me.id, role=Role(me.role), token=token)
    try:
        with backend._client(token) as client:
            me = _get(client, "/auth/me", Identity)
    except BackendError as exc:
        if exc.code == "unauthenticated":
            raise AuthenticationError("Session invalide ou expirée.") from None
        if exc.code == "forbidden":
            raise PermissionDeniedError("Accès refusé.") from None
        raise BackendUnavailableError("Service d'authentification indisponible.") from None
    if me.must_change_password:
        raise PermissionDeniedError("Changement de mot de passe requis.")
    try:
        role = Role(me.role)
    except ValueError:
        raise PermissionDeniedError("Rôle utilisateur non pris en charge.") from None
    with _CACHE_LOCK:
        if len(_IDENTITY_CACHE) >= 512:
            _IDENTITY_CACHE.clear()
        _IDENTITY_CACHE[digest] = (now + _CACHE_TTL_SECONDS, me)
    return UserContext(user_id=me.id, role=role, token=token)


def get_auth_backend(request: Request) -> RoleBackend:
    backend = getattr(request.app.state, "auth_backend", None)
    if backend is not None:
        return backend
    settings = get_settings()
    return RoleBackend(base_url=settings.backend_base_url)


def get_user_context(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    auth_backend: RoleBackend = Depends(get_auth_backend),
) -> UserContext:
    if credentials is None or not credentials.credentials:
        raise AuthenticationError("En-tête Authorization Bearer requis.")
    return resolve_token(credentials.credentials, auth_backend)


def require_role(user: UserContext, *roles: Role) -> None:
    if user.role not in roles:
        raise PermissionDeniedError("Cette action n'est pas disponible pour votre rôle.")
