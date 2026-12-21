"""Read only the signed-in manager's own requests, using the team's HTTP API."""
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError


class BackendError(Exception):
    """Safe error category. Never include provider bodies, tokens or request content."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class Projection(BaseModel):
    # Retain only fields needed by the comparison, e.g. omit names and emails.
    model_config = ConfigDict(strict=True, hide_input_in_errors=True)


class Owner(Projection):
    id: str = Field(min_length=1)


class Identity(Owner):
    role: str
    must_change_password: bool


class Position(Projection):
    location: str | None
    count: int | None


class Skill(Projection):
    name: str = Field(min_length=1)
    category: Literal["must", "learnable", "nice"]
    level: str | None
    years: int | None = Field(ge=0, le=60)


class Request(Projection):
    id: str = Field(pattern=r"^req_[a-z0-9]+$")
    manager: Owner
    title: str | None
    responsibilities: str | None
    positions: list[Position]
    skills: list[Skill]
    status: Literal["draft", "submitted", "returned", "approved", "rejected", "closed"]
    stage: int = Field(ge=1, le=9)
    version: int = Field(ge=1)
    created_at: datetime


class Page(Projection):
    items: list[Request]
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
    total: int = Field(ge=0)


class Posting(Projection):
    request_id: str
    title: str | None
    responsibilities: str | None
    status: Literal["draft", "submitted", "returned", "approved"]


@dataclass(frozen=True)
class History:
    requests: list[Request]
    postings: dict[str, Posting]
    unchecked_postings: int


def _get(client, path, schema, *, params=None, optional=False):
    try:
        response = client.get(path, params=params)
    except httpx.HTTPError:
        raise BackendError("backend_unavailable") from None
    if optional and response.status_code == 404:
        return None
    if response.status_code != 200:
        codes = {401: "unauthenticated", 403: "forbidden", 404: "not_found", 429: "rate_limited"}
        raise BackendError(codes.get(response.status_code, "backend_unavailable"))
    try:
        return schema.model_validate_json(response.content)
    except ValidationError:
        raise BackendError("unexpected_response") from None


class RoleBackend:
    """Construct with a server-configured API origin, never a URL from a chat message."""

    def __init__(self, base_url: str = "http://127.0.0.1:8000", *, transport=None):
        url = httpx.URL(base_url)
        if (not url.host or url.userinfo or url.query or url.fragment or url.path != "/"
                or (url.scheme != "https" and
                    (url.scheme != "http" or url.host not in {"127.0.0.1", "localhost", "::1"}))):
            raise ValueError("Use an HTTPS backend origin or local development server")
        self.base_url = url
        self.transport = transport

    def _client(self, token: str):
        if not isinstance(token, str) or not token or not token.isascii() or not token.isprintable() or " " in token:
            raise BackendError("unauthenticated")
        return httpx.Client(base_url=self.base_url, transport=self.transport, timeout=8,
                            follow_redirects=False, trust_env=False,
                            headers={"Authorization": f"Bearer {token}"})

    @staticmethod
    def _manager(client) -> Identity:
        me = _get(client, "/auth/me", Identity)
        if me.role != "manager" or me.must_change_password:
            raise BackendError("forbidden")
        return me

    def manager(self, token: str) -> Identity:
        """Resolve identity before accessing any local conversation or model."""
        with self._client(token) as client:
            return self._manager(client)

    def history(self, *, token: str, manager_id: str, current_id: str | None = None) -> History:
        with self._client(token) as client:
            me = self._manager(client)
            if me.id != manager_id:
                raise BackendError("forbidden")
            rows = {}
            total = None
            page = 1
            while True:
                data = _get(client, "/requests", Page, params={
                    "page": page, "page_size": 100, "sort": "-created_at"})
                if total is None:
                    total = data.total
                if (data.page != page or data.page_size != 100 or data.total != total
                        or len(data.items) != min(100, total - len(rows))):
                    raise BackendError("inconsistent_page")
                for item in data.items:
                    if item.manager.id != me.id:
                        raise BackendError("forbidden")
                    if item.id in rows:
                        raise BackendError("inconsistent_page")
                    rows[item.id] = item
                if len(rows) == total:
                    break
                page += 1

            rows.pop(current_id, None)
            # Posting reads are per request. Bound this extra work and report coverage.
            candidates = [r for r in rows.values() if r.status in ("approved", "closed")]
            postings = {}
            for row in candidates[:10]:
                posting = _get(client, f"/requests/{row.id}/posting", Posting, optional=True)
                if posting is not None:
                    if posting.request_id != row.id:
                        raise BackendError("unexpected_response")
                    postings[row.id] = posting
            return History(list(rows.values()), postings, max(0, len(candidates) - 10))
