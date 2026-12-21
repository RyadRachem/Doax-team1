from datetime import date

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app.core.config import Settings
from app.database.connection import init_db
from app.main import create_app
from app.orchestration.kits import KitDraft, KitQuestion, LLMKitWriter, check_draft, kit_messages
from app.schemas.scheduling import ShortlistedCandidate
from app.tools import mock_data
from app.tools.backend_client import MockBackendClient
from tests.actions.test_agent import ScriptedModel, call
from tests.conftest import FakeLLM, auth
from tests.orchestration.test_schedule_shortlist import FakeWriter

TODAY = date(2026, 12, 21)
EVALUATOR = auth("eval-1", "internal_evaluator")
CANDIDATE_L = ShortlistedCandidate.model_validate(mock_data.SHORTLISTS["REC-2026-024"][3])


# ---- kits ----

def test_cv_is_sent_as_flagged_data_without_identity():
    system, human = kit_messages(CANDIDATE_L, ["Architecture"], "Développeur Backend")
    assert "<data" in human.content and 'warning="' in human.content  # the injection line is flagged
    assert "Candidat L" not in human.content and "APP-214" not in human.content  # minimal data
    assert "jamais d'âge" in system.content and "français" in system.content


def test_questions_follow_the_cv_language():
    english = CANDIDATE_L.model_copy(update={"language": "en"})
    assert "anglais" in kit_messages(english, ["Architecture"], "x")[0].content


def test_check_draft_keeps_valid_questions_and_fills_gaps():
    draft = KitDraft(summary="<think>x</think>Bon profil.", focus_points=["Quel âge a-t-il ?", "PostgreSQL"],
                     questions=[KitQuestion(criterion="architecture", question="Q1 ?"),
                                KitQuestion(criterion="Architecture", question="Q2 ?"),
                                KitQuestion(criterion="Architecture", question="Q3 ?"),
                                KitQuestion(criterion="Architecture", question="Q4 ?"),
                                KitQuestion(criterion="Architecture", question="Avez-vous des enfants ?")])
    clean, notes = check_draft(draft, ["Architecture", "PostgreSQL"], "fr")
    arch = [q for q in clean.questions if q.criterion == "Architecture"]
    pg = [q for q in clean.questions if q.criterion == "PostgreSQL"]
    assert [q.question for q in arch] == ["Q1 ?", "Q2 ?", "Q3 ?"]  # max 3, name normalized
    assert len(pg) == 2 and pg[0].question.startswith("Décrivez")    # filled from template
    assert clean.summary == "Bon profil." and clean.focus_points == ["PostgreSQL"]
    assert any("PostgreSQL" in n for n in notes)


def test_long_text_is_cut_at_a_word():
    draft = KitDraft(summary="mot " * 400, questions=[])
    clean, _ = check_draft(draft, ["Architecture"], "fr")
    assert clean.summary.endswith("mot…") and len(clean.summary) <= 901


def test_llm_writer_uses_structured_output():
    seen = {}

    class Structured:
        def invoke(self, messages):
            seen["messages"] = messages
            return {"summary": "ok", "questions": [{"criterion": "Architecture", "question": "Q ?"}]}

    class Model:
        def with_structured_output(self, schema, method):
            seen["schema"], seen["method"] = schema, method
            return Structured()

    draft = LLMKitWriter(lambda: Model()).write(CANDIDATE_L, ["Architecture"], "x")
    assert isinstance(draft, KitDraft) and seen["schema"] is KitDraft and seen["method"] == "function_calling"


# ---- the chat no longer launches the orchestrator ----

def test_chat_hands_off_to_the_orchestrator_and_the_card_confirms(tmp_path):
    """CDC: « l'évaluateur interne demande à l'assistant d'organiser les entretiens des candidats shortlistés »."""
    db = str(tmp_path / "a.db")
    init_db(db)
    backend = MockBackendClient(db, today=TODAY)
    model = ScriptedModel([
        call("prepare_schedule_shortlist", {"recruitment": "backend", "instruction": "plutôt le matin"}),
        AIMessage(content="Voici le planning proposé."),
    ])
    app = create_app(settings=Settings(sqlite_path=db, backend_mode="mock", groq_api_key="", orchestrator_mode="code"),
                     llm=FakeLLM(), backend=backend, chat_model_factory=lambda: model,
                     kit_writer_factory=FakeWriter, today=lambda: TODAY)
    client = TestClient(app)
    turn = client.post("/assistant/conversations", headers=EVALUATOR,
                       json={"message": "Organise les entretiens des shortlistés du poste backend"}).json()
    assert "prepare_schedule_shortlist" in model.tool_names
    assert "prepare_reschedule_after_withdrawal" in model.tool_names
    card = turn["cards"][0]
    assert card["action_type"] == "schedule_shortlist" and card["status"] == "awaiting_confirmation"
    assert card["details_url"].startswith("/orchestrations/")

    done = client.post(f"/actions/{card['action_id']}/confirm", headers=EVALUATOR).json()
    assert done["status"] == "executed", done
    assert done["card"]["message"].startswith(("1 ", "2 ", "3 ", "4 ", "5 ")) and "créé(s)" in done["card"]["message"]
    assert done["card"]["details"]


def test_assessor_chat_cannot_launch_the_orchestrator(tmp_path):
    db = str(tmp_path / "a.db")
    init_db(db)
    model = ScriptedModel([AIMessage(content="ok")])
    app = create_app(settings=Settings(sqlite_path=db, backend_mode="mock", groq_api_key=""), llm=FakeLLM(),
                     backend=MockBackendClient(db, today=TODAY), chat_model_factory=lambda: model,
                     kit_writer_factory=FakeWriter, today=lambda: TODAY)
    TestClient(app).post("/assistant/conversations", headers=auth("asr-mehdi", "assessor"), json={"message": "salut"})
    assert "prepare_schedule_shortlist" not in model.tool_names
