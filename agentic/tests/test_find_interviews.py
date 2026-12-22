"""find_interviews: the recruitment filter, and no example values the model could copy as data."""
import inspect

from app.core.permissions import Role, UserContext
from app.runtime import agent as runtime
from app.runtime.agent import ChatAgent, FindInterviewsArgs, _matches_recruitment
from app.runtime.prompts import build_system_prompt
from app.database.connection import init_db
from app.tools.backend_client import HttpBackendClient, MockBackendClient

USER = UserContext(user_id="e", role=Role.internal_evaluator, token="test")


def _agent(backend):
    chat = object.__new__(ChatAgent)
    chat.backend = backend
    return chat


def test_reference_matches_id_exactly_and_title_by_words():
    assert _matches_recruitment("req_demo_eval", "req_demo_eval", "Ingénieur logiciel (démo)")
    assert _matches_recruitment("ingenieur logiciel", "req_demo_eval", "Ingénieur logiciel (démo)")
    assert not _matches_recruitment("req_demo", "req_demo_eval", "Ingénieur logiciel")
    assert not _matches_recruitment("", "req_demo_eval", "Ingénieur logiciel")


def test_real_backend_interviews_filter_by_recruitment(monkeypatch):
    items = [
        {"id": "int_1", "request_id": "req_a", "job_title": "Data Analyst", "candidate": {"full_name": "Amina B"},
         "starts_at": "2026-12-27T08:00:00Z", "assessors": [{"assessor_name": "Brahim"}], "status": "invited",
         "confirmed_at": None},
        {"id": "int_2", "request_id": "req_b", "job_title": "Ingénieur logiciel", "candidate": {"full_name": "Karim C"},
         "starts_at": "2026-12-27T09:00:00Z", "assessors": [{"assessor_name": "Chafia"}], "status": "invited",
         "confirmed_at": None},
    ]
    monkeypatch.setattr(runtime.Stage7, "interviews", lambda self, **f: iter(items))
    chat = _agent(object.__new__(HttpBackendClient))
    for wanted in ("req_b", "ingénieur logiciel"):
        data, _, _ = chat._find_interviews(USER, "c", FindInterviewsArgs(recruitment=wanted))
        assert [i["interview_id"] for i in data["interviews"]] == ["int_2"]
        assert data["interviews"][0]["recruitment"] == "req_b"
        assert data["interviews"][0]["job_title"] == "Ingénieur logiciel"
    data, _, _ = chat._find_interviews(USER, "c", FindInterviewsArgs())
    assert data["count"] == 2


def test_mock_interviews_filter_by_recruitment(tmp_path, monkeypatch):
    init_db(str(tmp_path / "mock.db"))
    backend = MockBackendClient(str(tmp_path / "mock.db"))
    allowed = {"REC-2026-024", "REC-2026-021"}
    monkeypatch.setattr(backend, "get_assignments", lambda user: allowed)
    chat = _agent(backend)
    everything, _, _ = chat._find_interviews(USER, "c", FindInterviewsArgs())
    data, _, _ = chat._find_interviews(USER, "c", FindInterviewsArgs(recruitment="REC-2026-021"))
    assert everything["count"] > data["count"]
    assert data["interviews"] and {i["recruitment"] for i in data["interviews"]} == {"REC-2026-021"}
    by_title, _, _ = chat._find_interviews(USER, "c", FindInterviewsArgs(recruitment="data analyst"))
    assert by_title["interviews"] == data["interviews"]


def test_tool_descriptions_carry_no_example_names():
    """The model copied "ex. Mehdi" / "ex. Candidat A" into an answer without calling the tool."""
    source = inspect.getsource(runtime)
    for bait in ("ex. Mehdi", "évite Mehdi", "ex. Candidat", "ex. Développeur", "ex. APP-", "ex. Architecture"):
        assert bait not in source
    prompt = build_system_prompt("internal_evaluator", __import__("datetime").date(2026, 12, 22), [])
    assert "appelle d'abord l'outil de lecture" in prompt
