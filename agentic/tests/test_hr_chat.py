"""DRH chat: read-only queue of what waits for an HR decision, read from the real backend."""
from app.core.exceptions import NotFoundError
from app.core.permissions import Role, UserContext
from app.runtime.agent import CHAT_ROLES, HTTP_TOOLS, ChatAgent, HrQueueArgs
from app.tools.backend_client import HttpBackendClient

HR = UserContext(user_id="h", role=Role.hr, token="test")


def _agent(backend):
    chat = object.__new__(ChatAgent)
    chat.backend = backend
    return chat


def test_hr_may_chat_but_only_reads():
    assert Role.hr in CHAT_ROLES
    assert HTTP_TOOLS[Role.hr] == {"list_hr_queue"}


def test_hr_queue_lists_what_waits_for_the_drh(monkeypatch):
    backend = object.__new__(HttpBackendClient)
    rows = [
        {"id": "req_a", "title": "Data Analyst", "status": "submitted", "stage": 2, "manager": {"full_name": "M"}},
        {"id": "req_b", "title": "Ingénieur", "status": "approved", "stage": 4, "manager": {"full_name": "M"}},
        {"id": "req_c", "title": "Comptable", "status": "approved", "stage": 6, "manager": {"full_name": "M"}},
    ]
    statuses = {"/requests/req_b/posting": "submitted", "/requests/req_c/posting": "approved",
                "/requests/req_c/strategy": "approved"}

    def fake_request(user, method, path, **kw):
        if path not in statuses:
            raise NotFoundError("absent")
        return {"status": statuses[path]}

    monkeypatch.setattr(backend, "_requests", lambda user, **p: rows)
    monkeypatch.setattr(backend, "_request", fake_request)
    data, card, _ = _agent(backend)._hr_queue(HR, "c", HrQueueArgs())
    assert card is None
    by_title = {r["job_title"]: r for r in data["requests"]}
    assert by_title["Data Analyst"]["waiting_for_hr"] == ["validation de la demande"]
    assert by_title["Ingénieur"]["waiting_for_hr"] == ["validation de l'annonce"]
    assert by_title["Ingénieur"]["strategy"] == "aucune"
    assert by_title["Comptable"]["waiting_for_hr"] == []
    pending, _, _ = _agent(backend)._hr_queue(HR, "c", HrQueueArgs(pending_only=True))
    assert {r["job_title"] for r in pending["requests"]} == {"Data Analyst", "Ingénieur"}
