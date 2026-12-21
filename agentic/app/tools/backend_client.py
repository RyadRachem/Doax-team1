"""The only place that talks to the backend. Swap MockBackendClient for HttpBackendClient when the API exists.

Endpoint paths in HttpBackendClient are our proposal (see docs/agentic-contracts.md), to agree with the backend team.
"""

import json
import uuid
from typing import Protocol

import httpx

from app.core.exceptions import BackendUnavailableError, NotFoundError, PermissionDeniedError
from app.core.permissions import Role, UserContext
from app.database.connection import connect
from app.schemas.recruitment import SubmittedRequest
from app.tools import mock_data


class BackendClient(Protocol):
    def get_existing_requests(self, user: UserContext) -> list[dict]: ...
    def get_recruitments(self, user: UserContext) -> list[dict]: ...
    def submit_hiring_request(self, user: UserContext, request: SubmittedRequest) -> str: ...
    def get_hiring_request(self, user: UserContext, request_id: str) -> SubmittedRequest: ...
    def list_hiring_requests(self, user: UserContext) -> list[SubmittedRequest]: ...


class MockBackendClient:
    """Fake backend: reads mock_data, stores submitted requests in the local SQLite file."""

    def __init__(self, db_path: str):
        self.db_path = db_path

    def get_existing_requests(self, user: UserContext) -> list[dict]:
        return [dict(r) for r in mock_data.HIRING_REQUESTS]

    def get_recruitments(self, user: UserContext) -> list[dict]:
        return [dict(r) for r in mock_data.RECRUITMENTS]

    def submit_hiring_request(self, user: UserContext, request: SubmittedRequest) -> str:
        request_id = request.request_id or f"REQ-{uuid.uuid4().hex[:8].upper()}"
        payload = request.model_copy(update={"request_id": request_id})
        with connect(self.db_path) as db:
            db.execute(
                "INSERT INTO mock_hiring_requests (request_id, manager_id, payload) VALUES (?, ?, ?)",
                (request_id, user.user_id, payload.model_dump_json()),
            )
        return request_id

    def get_hiring_request(self, user: UserContext, request_id: str) -> SubmittedRequest:
        with connect(self.db_path) as db:
            row = db.execute(
                "SELECT manager_id, payload FROM mock_hiring_requests WHERE request_id = ?", (request_id,)
            ).fetchone()
        if row is None:
            raise NotFoundError("Demande introuvable.")
        if user.role != Role.hr and row["manager_id"] != user.user_id:
            # Same answer as "not found": never reveal that a request exists.
            raise NotFoundError("Demande introuvable.")
        return SubmittedRequest.model_validate(json.loads(row["payload"]))

    def list_hiring_requests(self, user: UserContext) -> list[SubmittedRequest]:
        query = "SELECT payload FROM mock_hiring_requests"
        params: tuple = ()
        if user.role != Role.hr:
            query += " WHERE manager_id = ?"
            params = (user.user_id,)
        with connect(self.db_path) as db:
            rows = db.execute(query + " ORDER BY created_at DESC", params).fetchall()
        return [SubmittedRequest.model_validate(json.loads(r["payload"])) for r in rows]


class HttpBackendClient:
    """Real backend over HTTP, with the user's own token so the backend enforces permissions."""

    def __init__(self, base_url: str, timeout: float = 10):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _request(self, user: UserContext, method: str, path: str, **kwargs) -> dict | list:
        headers = {"Authorization": f"Bearer {user.token}"} if user.token else {}
        try:
            response = httpx.request(method, f"{self.base_url}{path}", headers=headers,
                                     timeout=self.timeout, **kwargs)
        except httpx.HTTPError as exc:
            raise BackendUnavailableError(f"Backend injoignable : {exc.__class__.__name__}") from exc
        if response.status_code == 403:
            raise PermissionDeniedError("Accès refusé par le backend.")
        if response.status_code == 404:
            raise NotFoundError("Ressource introuvable.")
        if response.status_code >= 400:
            raise BackendUnavailableError(f"Erreur backend ({response.status_code}).")
        return response.json()

    def get_existing_requests(self, user: UserContext) -> list[dict]:
        return self._request(user, "GET", "/api/hiring-requests")

    def get_recruitments(self, user: UserContext) -> list[dict]:
        return self._request(user, "GET", "/api/recruitments")

    def submit_hiring_request(self, user: UserContext, request: SubmittedRequest) -> str:
        data = self._request(user, "POST", "/api/hiring-requests", json=request.model_dump(mode="json"))
        return data["request_id"]

    def get_hiring_request(self, user: UserContext, request_id: str) -> SubmittedRequest:
        return SubmittedRequest.model_validate(self._request(user, "GET", f"/api/hiring-requests/{request_id}"))

    def list_hiring_requests(self, user: UserContext) -> list[SubmittedRequest]:
        return [SubmittedRequest.model_validate(r) for r in self._request(user, "GET", "/api/hiring-requests")]
