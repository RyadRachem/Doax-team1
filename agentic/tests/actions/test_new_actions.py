"""Chat actions for CDC point 2: unavailability, replace assessor, form reminders, shortlist / reject."""

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app.core.config import Settings
from app.core.permissions import Role, UserContext
from app.database.connection import init_db
from app.main import create_app
from app.tools.backend_client import MockBackendClient
from tests.actions.test_agent import TODAY, ScriptedModel, call
from tests.conftest import FakeLLM, auth

TUESDAY = "2026-12-29"  # the mock interviews are on next Tuesday
EVALUATOR = UserContext(user_id="eval-1", role=Role.internal_evaluator)
RECRUITER = UserContext(user_id="rec-1", role=Role.recruiter)
MEHDI = UserContext(user_id="asr-mehdi", role=Role.assessor)


@pytest.fixture
def env(tmp_path):
    db = str(tmp_path / "t.db")
    init_db(db)
    backend = MockBackendClient(db, today=TODAY)
    model = ScriptedModel([])
    app = create_app(settings=Settings(sqlite_path=db, backend_mode="mock", groq_api_key="", orchestrator_mode="code"),
                     llm=FakeLLM(), backend=backend, chat_model_factory=lambda: model, today=lambda: TODAY)
    return app.state.actions, backend, app, model


def prepare(service, user, action_type, conversation="c1", **params):
    return service.prepare(user, conversation, action_type, params)


def kinds(backend, kind):
    return [n for n in backend.list_notifications() if n["kind"] == kind]


# ---- the chat offers each action only to the right role ----

@pytest.mark.parametrize("who, offered, hidden", [
    (auth("asr-mehdi", "assessor"), ["prepare_declare_unavailability"],
     ["prepare_replace_assessor", "prepare_remind_missing_evaluations", "prepare_decide_application"]),
    (auth("eval-1", "internal_evaluator"), ["prepare_replace_assessor", "prepare_remind_missing_evaluations"],
     ["prepare_declare_unavailability", "prepare_decide_application"]),
    (auth("rec-1", "recruiter"), ["prepare_decide_application", "prepare_draft_candidate_message"],
     ["prepare_declare_unavailability", "prepare_replace_assessor", "prepare_remind_missing_evaluations"]),
])
def test_each_role_gets_its_own_tools(env, who, offered, hidden):
    _, _, app, model = env
    model.replies = [AIMessage(content="ok")]
    TestClient(app).post("/assistant/conversations", headers=who, json={"message": "bonjour"})
    assert set(offered) <= set(model.tool_names)
    assert not set(hidden) & set(model.tool_names)


def test_forced_call_for_another_role_is_refused(env):
    service, *_ = env
    assert prepare(service, EVALUATOR, "decide_application", candidate="N", decision="rejeter",
                   reason="x").status == "forbidden"


# ---- assessor declares unavailability ----

def test_assessor_declares_unavailability_and_the_staff_is_told(env):
    service, backend, *_ = env
    out = prepare(service, MEHDI, "declare_unavailability", date=TUESDAY, start_time="13:00",
                  reason="rendez-vous important")
    assert out.status == "ready"
    assert [r.label for r in out.card.rows] == ["Candidat H", "Candidat A", "Candidat E", "Candidat B"]
    assert backend.list_notifications() == []  # nothing before the click

    done = service.confirm(MEHDI, out.card.action_id)
    assert done.status == "executed"
    notes = {n["recipient"]: n for n in kinds(backend, "assessor_unavailable")}
    assert set(notes) == {"eval-1", "rec-2"}  # REC-2026-021 has no internal evaluator: its recruiter is told
    assert any(u.assessor_id == "asr-mehdi" and u.reason == "rendez-vous important"
               for u in backend.get_unavailability(MEHDI))


def test_past_date_and_missing_reason(env):
    service, *_ = env
    assert prepare(service, MEHDI, "declare_unavailability", date="2026-12-01", reason="x").status == "invalid"
    missing = prepare(service, MEHDI, "declare_unavailability", conversation="c2", date=TUESDAY)
    assert missing.status == "missing"


def test_unavailability_without_interviews_is_still_recorded(env):
    service, backend, *_ = env
    out = prepare(service, MEHDI, "declare_unavailability", date="2027-01-05", reason="formation")
    assert out.status == "ready" and out.card.rows == []
    assert service.confirm(MEHDI, out.card.action_id).status == "executed"
    assert kinds(backend, "assessor_unavailable") == []


# ---- evaluator replaces an assessor ----

def test_replace_assessor_checks_then_applies(env):
    service, backend, *_ = env
    ambiguous = prepare(service, EVALUATOR, "replace_assessor", candidate="A", new_assessor="Amel", reason="charge")
    assert ambiguous.status == "ambiguous" and set(ambiguous.options) == {"Mehdi", "Lotfi"}

    out = prepare(service, EVALUATOR, "replace_assessor", candidate="A", current_assessor="Mehdi",
                  new_assessor="Amel", reason="charge de travail")
    assert out.status == "ready", out.message
    done = service.confirm(EVALUATOR, out.card.action_id)
    assert done.status == "executed"
    interview = next(i for i in backend.get_interviews(EVALUATOR) if i.interview_id == "INT-101")
    assert [s.assessor_id for s in interview.assessors] == ["asr-amel", "asr-lotfi"]
    assert any(n["recipient"] == "asr-amel" for n in kinds(backend, "assessor_assigned"))


@pytest.mark.parametrize("candidate, new, expected", [
    ("Candidat C", "Samia", "n'évalue pas"),          # not qualified for Architecture
    ("Candidat E", "Amel", "indisponible"),          # Amel is away Tuesday 15:00-17:00
    ("Candidat B", "Yacine", None),                  # free and qualified: ready
    ("Candidat H", "Yacine", "Aucun entretien"),     # other recruitment: hidden from this evaluator
])
def test_replace_assessor_refusals(env, candidate, new, expected):
    service, *_ = env
    out = prepare(service, EVALUATOR, "replace_assessor", candidate=candidate, new_assessor=new, reason="test")
    if expected is None:
        assert out.status == "ready", out.message
    else:
        assert out.status != "ready" and expected in out.message


def test_busy_assessor_is_refused(env):
    service, *_ = env
    out = prepare(service, EVALUATOR, "replace_assessor", candidate="A", current_assessor="Mehdi",
                  new_assessor="Yacine", reason="test")  # Yacine already has Candidat D at the same time
    assert out.status == "blocked" and "déjà un entretien" in out.message


def test_second_proposal_on_the_same_interview_becomes_stale(env):
    service, *_ = env
    first = prepare(service, EVALUATOR, "replace_assessor", "c1", candidate="C", new_assessor="Yacine", reason="a")
    second = prepare(service, EVALUATOR, "replace_assessor", "c2", candidate="C", new_assessor="Amel", reason="b")
    assert service.confirm(EVALUATOR, first.card.action_id).status == "executed"
    assert service.confirm(EVALUATOR, second.card.action_id).status == "stale"


# ---- evaluator reminds missing evaluation forms ----

def test_reminders_one_per_assessor_on_my_recruitments_only(env):
    service, backend, *_ = env
    out = prepare(service, EVALUATOR, "remind_missing_evaluations")
    assert out.status == "ready"
    assert {r.label: r.note for r in out.card.rows} == {"Mehdi": "2 fiche(s) manquante(s)",
                                                         "Samia": "1 fiche(s) manquante(s)"}  # Yacine: other rec.
    assert service.confirm(EVALUATOR, out.card.action_id).status == "executed"
    assert sorted(n["recipient"] for n in kinds(backend, "evaluation_form_reminder")) == ["asr-mehdi", "asr-samia"]


def test_reminder_for_one_assessor(env):
    service, *_ = env
    out = prepare(service, EVALUATOR, "remind_missing_evaluations", assessor="Samia")
    assert out.status == "ready" and [r.label for r in out.card.rows] == ["Samia"]
    assert prepare(service, EVALUATOR, "remind_missing_evaluations", "c2", assessor="Lotfi").status == "nothing_to_do"


# ---- recruiter shortlists / rejects ----

def test_shortlist_then_the_orchestrator_sees_the_candidate(env):
    service, backend, *_ = env
    out = prepare(service, RECRUITER, "decide_application", candidate="N", decision="présélectionner",
                  reason="Python et PostgreSQL solides")
    assert out.status == "ready" and out.card.rows[0].after == "présélectionnée"
    assert service.confirm(RECRUITER, out.card.action_id).status == "executed"
    assert "APP-216" in [c.application_id for c in backend.get_shortlist(RECRUITER, "REC-2026-024")]


def test_reject_removes_from_shortlist(env):
    service, backend, *_ = env
    out = prepare(service, RECRUITER, "decide_application", candidate="Candidat K", decision="rejeter",
                  reason="PostgreSQL absent du profil")
    assert out.status == "ready"
    assert service.confirm(RECRUITER, out.card.action_id).status == "executed"
    assert "APP-213" not in [c.application_id for c in backend.get_shortlist(RECRUITER, "REC-2026-024")]


@pytest.mark.parametrize("candidate, decision, reason, status", [
    ("Candidat O", "rejeter", "trop âgé pour l'équipe", "invalid"),    # discriminatory reason refused in code
    ("Candidat O", "rejeter", "elle est enceinte", "invalid"),
    ("Candidat O", "peut-être", "x", "invalid"),                      # unknown decision
    ("Candidat P", "présélectionner", "finalement oui", "blocked"),  # already rejected
    ("Candidat I", "présélectionner", "déjà fait", "nothing_to_do"),  # already shortlisted
    ("Candidat Q", "rejeter", "hors périmètre", "not_found"),          # other recruiter's recruitment
])
def test_decision_refusals(env, candidate, decision, reason, status):
    service, *_ = env
    out = prepare(service, RECRUITER, "decide_application", candidate=candidate, decision=decision, reason=reason)
    assert out.status == status, out.message


def test_chat_flow_reject_then_message(env):
    """Recruiter in the chat: reject with a reason, confirm, then prepare the candidate's message."""
    _, backend, app, model = env
    model.replies = [
        call("prepare_decide_application", {"candidate": "Candidat O", "decision": "rejeter",
                                            "reason": "Spring Boot insuffisant"}, 1),
        AIMessage(content="Voici la carte."),
    ]
    client = TestClient(app)
    rec = auth("rec-1", "recruiter")
    turn = client.post("/assistant/conversations", headers=rec, json={"message": "rejette le candidat O"}).json()
    card = turn["cards"][0]
    assert card["action_type"] == "decide_application"
    assert client.post(f"/actions/{card['action_id']}/confirm", headers=rec).json()["status"] == "executed"

    model.replies = [
        call("prepare_draft_candidate_message", {"kind": "rejected", "role_title": "Développeur Backend",
                                                 "candidates": [{"candidate_id": "APP-217", "name": "Candidat O",
                                                                 "cv_language": "en"}]}, 2),
        AIMessage(content="Message prêt."),
    ]
    turn = client.post(f"/assistant/conversations/{turn['conversation_id']}/messages", headers=rec,
                       json={"message": "prépare son message"}).json()
    message_card = turn["cards"][0]
    assert message_card["action_type"] == "draft_candidate_message"
    assert "Update on Your Application" in message_card["rows"][0]["after"]  # English CV -> English message
