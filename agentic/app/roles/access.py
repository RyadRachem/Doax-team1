"""Server-side role and assignment boundary. No permission cache."""
from hashlib import sha256
from threading import Lock
from time import monotonic, time

from pydantic import BaseModel, ConfigDict, Field

from app.roles.backend import BackendError, Identity, Projection, _get

# Proposed backend stage names. New stages default to no tools.
TOOLS = {
    "recruiter": {"screening":{"search_cvs","why_not"}, "shortlist":{"search_cvs","why_not"}},
    "internal_evaluator": {"evaluation":{"why_not"}},
    "assessor": {"interview":{"why_not"}},
    "manager": {},
}


class Access(Projection):
    request_id: str
    user_id: str
    role: str
    stage: str
    expires_at: int
    authorized_ids: list[str] = Field(max_length=5000)
    allowed_skills: list[str] = Field(max_length=100)
    tools: list[str]


class Call(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    request_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,100}$")
    question: str = Field(min_length=1,max_length=500)
    tool: str = Field(pattern=r"^(search_cvs|why_not)$")
    application_id: str | None = Field(default=None,pattern=r"^[A-Za-z0-9_-]{1,100}$")


class AccessControl:
    def __init__(self, backend, ttl=10):
        self.backend = backend
        self.ttl = min(ttl,30)
        self.cache = {}
        self.lock = Lock()

    def identity(self, token):
        if not isinstance(token,str) or not token:
            raise BackendError("unauthenticated")
        key = sha256(token.encode()).digest()
        now = monotonic()
        with self.lock:
            cached = self.cache.get(key)
            if cached and cached[0] > now:
                return cached[1]
        with self.backend._client(token) as client:
            me = _get(client,"/auth/me",Identity)
        if me.role not in TOOLS or me.must_change_password:
            raise BackendError("forbidden")
        with self.lock:
            if len(self.cache) >= 512:
                self.cache.clear()
            self.cache[key] = now+self.ttl,me
        return me

    def scope(self, token, me, request_id):
        if not TOOLS.get(me.role):
            raise BackendError("forbidden")
        with self.backend._client(token) as client:
            access = _get(client,f"/requests/{request_id}/agent-access",Access)
        if ((access.user_id,access.role,access.request_id) != (me.id,me.role,request_id)
                or access.expires_at <= time() or any(not x.strip() for x in access.authorized_ids)):
            raise BackendError("forbidden")
        return access

    @staticmethod
    def available(access):
        return sorted(TOOLS.get(access.role,{}).get(access.stage,set()).intersection(access.tools))

    def authorize(self, token, me, call):
        access = self.scope(token, me, call.request_id)
        if call.tool not in self.available(access):
            raise BackendError("forbidden")
        ids = set(access.authorized_ids)
        if call.tool == "why_not":
            if call.application_id not in ids:
                raise BackendError("forbidden")
            ids = {call.application_id}
        elif call.application_id is not None:
            raise BackendError("forbidden")
        return ids, {s.casefold() for s in access.allowed_skills}
