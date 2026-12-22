"""Structured review form: the manager can stop the questions at any time, edit the request, save it as a draft
and submit it, and a failed submission is retried on the same backend request (never a duplicate)."""
import pytest

from app.core.exceptions import BackendUnavailableError
from app.manager.draft import DraftUpdate
from app.manager.interview import RequestAssistant
from app.memory.conversations import ConversationStore
from app.schemas.recruitment import RecruitmentDraft, SkillCategory, SkillRequirement
from tests.conftest import MANAGER, OTHER_MANAGER

BASE = "/manager/request-assistant/conversations"

EDITED = {
    "job_title": "Analyste BI", "department": "Data", "reason": "workload",
    "justification": "Hausse des demandes de tableaux de bord.", "headcount": 1, "location": "Alger",
    "start_date": "2027-03-01", "responsibilities": ["Construire les tableaux de bord", "  "],
    "skills": [{"name": "SQL", "category": "must_have"}, {"name": "Power BI", "category": "learnable"},
               {"name": "  ", "category": "nice_to_have"}],
    "experience": "2 ans", "languages": ["français", "anglais"], "tools": ["Power BI"],
    "additional_info": "Télétravail partiel",
}


def test_stop_early_edit_return_to_chat_save_and_submit_same_request(make_client):
    client, _ = make_client([DraftUpdate(job_title="Analyste")])
    conv = client.post(BASE, json={"message": "Je cherche un analyste"}, headers=MANAGER).json()["conversation_id"]

    # After the first message the form can be opened: what blocks sending is listed, nothing is invented.
    review = client.get(f"{BASE}/{conv}/draft", headers=MANAGER).json()
    assert review["can_submit"] is False and review["blocking"]
    assert review["draft"]["job_title"] == "Analyste"

    # The manager edits everything in the form: blanks are dropped, the rest is kept as typed.
    review = client.put(f"{BASE}/{conv}/draft", json={"draft": EDITED}, headers=MANAGER).json()
    assert review["can_submit"] is True and review["blocking"] == []
    assert review["draft"]["responsibilities"] == ["Construire les tableaux de bord"]
    assert [s["name"] for s in review["draft"]["skills"]] == ["SQL", "Power BI"]

    # Back to the chat: the edits are still there after another message.
    client.post(f"{BASE}/{conv}/messages", json={"message": "Rien à ajouter"}, headers=MANAGER)
    kept = client.get(f"{BASE}/{conv}/draft", headers=MANAGER).json()["draft"]
    assert kept["justification"] == EDITED["justification"] and kept["tools"] == ["Power BI"]

    saved = client.post(f"{BASE}/{conv}/save-draft", json={}, headers=MANAGER).json()
    again = client.post(f"{BASE}/{conv}/save-draft", json={"draft": EDITED}, headers=MANAGER).json()
    assert saved["status"] == "draft" and again["request_id"] == saved["request_id"]  # same draft updated

    sent = client.post(f"{BASE}/{conv}/submit", json={"confirm": True, "draft": EDITED}, headers=MANAGER).json()
    assert sent["request_id"] == saved["request_id"]  # the saved draft is the request sent to HR
    # Once sent, the form is read-only.
    assert client.put(f"{BASE}/{conv}/draft", json={"draft": EDITED}, headers=MANAGER).status_code == 409


def test_another_manager_cannot_read_or_edit_the_form(make_client):
    client, _ = make_client()
    conv = client.post(BASE, json={}, headers=MANAGER).json()["conversation_id"]
    assert client.get(f"{BASE}/{conv}/draft", headers=OTHER_MANAGER).status_code == 404
    assert client.put(f"{BASE}/{conv}/draft", json={"draft": EDITED}, headers=OTHER_MANAGER).status_code == 404
    assert client.post(f"{BASE}/{conv}/save-draft", json={}, headers=OTHER_MANAGER).status_code == 404


def test_optional_fields_never_block_sending(make_client):
    client, _ = make_client()
    conv = client.post(BASE, json={}, headers=MANAGER).json()["conversation_id"]
    minimal = {k: EDITED[k] for k in ("job_title", "reason", "headcount", "location", "start_date",
                                      "responsibilities", "skills")}
    review = client.put(f"{BASE}/{conv}/draft", json={"draft": minimal}, headers=MANAGER).json()
    assert review["can_submit"] is True  # no department, experience, languages... and still sendable


class _FlakyBackend:
    """Creates the request, then fails the first submission (network error), like a real outage."""

    def __init__(self):
        self.created, self.submitted, self.fail_next = [], [], True

    def get_existing_requests(self, user):
        return []

    def get_recruitments(self, user):
        return []

    def create_or_update_request(self, user, draft, request_id):
        self.created.append(request_id)
        return {"id": request_id or "req_1", "version": 2 if request_id else 1}

    def submit_request(self, user, row):
        if self.fail_next:
            self.fail_next = False
            raise BackendUnavailableError("Backend injoignable")
        self.submitted.append(row["id"])
        return row["id"]


def test_failed_submission_is_retried_on_the_same_backend_request(tmp_path):
    from app.core.permissions import Role, UserContext
    from app.database.connection import init_db

    db = str(tmp_path / "a.db")
    init_db(db)
    store = ConversationStore(db)
    backend = _FlakyBackend()
    assistant = RequestAssistant(store=store, backend=backend, llm=None)
    user = UserContext(user_id="mgr-1", role=Role.manager, token="t")
    state = store.create("mgr-1", "fr")
    draft = RecruitmentDraft(job_title="Analyste", reason="workload", headcount=1, location="Alger",
                             start_date="2027-03-01", responsibilities=["Tableaux de bord"],
                             skills=[SkillRequirement(name="SQL", category=SkillCategory.must_have)])

    with pytest.raises(BackendUnavailableError):
        assistant.submit(user, state.id, True, None, draft)
    assert store.get(state.id, "mgr-1").backend_request_id == "req_1"  # remembered before submitting

    out = assistant.submit(user, state.id, True)
    assert out.request_id == "req_1"
    assert backend.created == [None, "req_1"]  # the retry updates the same request, it does not create one
    assert backend.submitted == ["req_1"]
