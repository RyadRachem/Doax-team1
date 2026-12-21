"""The chat agent's tool loop, run with a scripted model instead of a real LLM."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, SystemMessage, ToolMessage

from app.core.config import Settings
from app.database.connection import init_db
from app.main import create_app
from app.tools import mock_data
from app.tools.backend_client import MockBackendClient
from tests.conftest import FakeLLM

TODAY = date(2026, 12, 21)
TUESDAY = (mock_data.next_monday(TODAY) + timedelta(days=1)).isoformat()
EVALUATOR = {"X-User-Id": "eval-1", "X-User-Role": "internal_evaluator"}
ASSESSOR = {"X-User-Id": "asr-mehdi", "X-User-Role": "assessor"}
MANAGER = {"X-User-Id": "mgr-1", "X-User-Role": "manager"}


def call(name, args, n=1):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"call-{n}"}])


class ScriptedModel:
    """Plays back the given replies in order and records what the agent sent it."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.tool_names: list[str] = []
        self.seen: list[list] = []

    def bind_tools(self, schemas):
        self.tool_names = [s["function"]["name"] for s in schemas]
        return self

    def invoke(self, messages):
        self.seen.append(list(messages))
        return self.replies.pop(0) if self.replies else AIMessage(content="ok")


@pytest.fixture
def make(tmp_path):
    def _make(replies):
        db = str(tmp_path / "t.db")
        init_db(db)
        backend = MockBackendClient(db, today=TODAY)
        model = ScriptedModel(replies)
        settings = Settings(sqlite_path=db, backend_mode="mock", groq_api_key="")
        app = create_app(settings=settings, llm=FakeLLM(), backend=backend, chat_model_factory=lambda: model)
        return TestClient(app), model, backend
    return _make


FULL = {"assessor": "Mehdi", "date": TUESDAY, "start_time": "13:00", "reason": "visite client"}


def test_evaluator_prepares_then_confirms_with_the_card(make):
    client, model, backend = make([
        call("find_interviews", {"assessor": "Mehdi", "date": TUESDAY}, 1),
        call("prepare_reschedule_after_withdrawal", FULL, 2),
        AIMessage(content="<think>hmm</think>Voici ma proposition."),
    ])
    turn = client.post("/assistant/conversations", headers=EVALUATOR,
                       json={"message": "Mehdi ne peut pas venir mardi après-midi"}).json()
    assert turn["assistant_message"] == "Voici ma proposition."
    assert [s["tool"] for s in turn["steps"]] == ["find_interviews", "prepare_reschedule_after_withdrawal"]
    card = turn["cards"][0]
    assert card["type"] == "pending_action" and card["status"] == "awaiting_confirmation"
    assert backend.list_notifications() == []  # the model alone changed nothing

    # tool results reach the model wrapped as data, never as instructions
    tool_messages = [m for m in model.seen[-1] if isinstance(m, ToolMessage)]
    assert tool_messages and all(m.content.startswith("<data") for m in tool_messages)

    reopened = client.get(f"/assistant/conversations/{turn['conversation_id']}", headers=EVALUATOR).json()
    assert reopened["open_cards"][0]["action_id"] == card["action_id"]

    done = client.post(f"/actions/{card['action_id']}/confirm", headers=EVALUATOR).json()
    assert done["status"] == "executed"
    assert len(backend.list_notifications()) > 0
    again = client.post(f"/actions/{card['action_id']}/confirm", headers=EVALUATOR).json()
    assert again["status"] == "executed"  # double click: nothing sent twice
    messages = client.get(f"/assistant/conversations/{turn['conversation_id']}", headers=EVALUATOR).json()
    assert messages["open_cards"] == []


def test_assessor_does_not_get_the_write_tool_and_a_forced_call_is_refused(make):
    client, model, backend = make([
        call("prepare_reschedule_after_withdrawal", FULL),
        AIMessage(content="Je ne peux pas."),
    ])
    turn = client.post("/assistant/conversations", headers=ASSESSOR,
                       json={"message": "reprogramme tout"}).json()
    assert "prepare_reschedule_after_withdrawal" not in model.tool_names
    assert "list_assessors" not in model.tool_names
    assert turn["steps"][0]["status"] == "forbidden" and turn["cards"] == []


def test_manager_cannot_use_this_assistant(make):
    client, _, _ = make([])
    assert client.post("/assistant/conversations", headers=MANAGER, json={}).status_code == 403


def test_repeating_the_same_call_stops_the_agent(make):
    loop = [call("find_interviews", {"assessor": "Mehdi"}, n) for n in range(10)]
    client, _, _ = make(loop)
    turn = client.post("/assistant/conversations", headers=EVALUATOR, json={"message": "entretiens ?"}).json()
    assert turn["stopped_reason"]
    assert "arrêté" in turn["assistant_message"]


def test_missing_information_is_asked_then_remembered(make):
    client, model, _ = make([
        call("prepare_reschedule_after_withdrawal", {"assessor": "Mehdi"}, 1),
        AIMessage(content="Quel jour et pour quel motif ?"),
        call("prepare_reschedule_after_withdrawal", {"date": TUESDAY, "start_time": "13:00", "reason": "malade"}, 2),
        AIMessage(content="Voici ma proposition."),
    ])
    first = client.post("/assistant/conversations", headers=EVALUATOR,
                        json={"message": "Mehdi se désiste"}).json()
    assert first["cards"] == [] and first["steps"][0]["status"] == "missing"
    second = client.post(f"/assistant/conversations/{first['conversation_id']}/messages", headers=EVALUATOR,
                         json={"message": f"le {TUESDAY} après-midi, il est malade"}).json()
    assert second["cards"] and second["cards"][0]["status"] == "awaiting_confirmation"
    # the second turn's system prompt told the model what was already collected
    system = next(m for m in model.seen[2] if isinstance(m, SystemMessage)).content
    assert "Mehdi" in system


def test_bad_arguments_and_unknown_tools_do_not_crash(make):
    client, _, _ = make([
        AIMessage(content="", tool_calls=[
            {"name": "delete_everything", "args": {}, "id": "a"},
            {"name": "find_interviews", "args": {"date": 12}, "id": "b"},
        ]),
        AIMessage(content="Désolé."),
    ])
    turn = client.post("/assistant/conversations", headers=EVALUATOR, json={"message": "x"}).json()
    assert [s["status"] for s in turn["steps"]] == ["forbidden", "invalid"]


def test_other_user_cannot_open_my_conversation_or_confirm(make):
    client, _, _ = make([call("prepare_reschedule_after_withdrawal", FULL), AIMessage(content="ok")])
    turn = client.post("/assistant/conversations", headers=EVALUATOR, json={"message": "x"}).json()
    other = {"X-User-Id": "rec-1", "X-User-Role": "recruiter"}
    assert client.get(f"/assistant/conversations/{turn['conversation_id']}", headers=other).status_code == 404
    assert client.post(f"/actions/{turn['cards'][0]['action_id']}/confirm", headers=other).status_code == 404


def test_a_proposal_claimed_without_the_tool_is_corrected(make):
    client, model, _ = make([
        AIMessage(content="Voici la proposition, confirmez la carte."),  # lie: no tool was called
        call("prepare_reschedule_after_withdrawal", FULL),
        AIMessage(content="Voici ma proposition."),
    ])
    turn = client.post("/assistant/conversations", headers=EVALUATOR, json={"message": "Mehdi se désiste"}).json()
    assert turn["cards"], "after the automatic correction the model prepared a real card"
    assert any("Contrôle automatique" in str(m.content) for m in model.seen[1])
