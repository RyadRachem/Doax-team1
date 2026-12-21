"""The orchestrator as a team of agents, run with a scripted model (no network).

ScriptedModel plays the replies in order, whichever agent is asking: the supervisor and the specialists run one
after the other, so the script reads like the conversation between them.
"""

import time
from datetime import date

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app.agents.shortlist_crew import DelegateArgs, ShortlistCrew
from app.core.config import Settings
from app.core.permissions import Role, UserContext
from app.database.connection import init_db
from app.main import create_app
from app.orchestration.engine import RunContext
from app.tools.backend_client import MockBackendClient
from tests.actions.test_agent import ScriptedModel
from tests.conftest import FakeLLM
from tests.orchestration.test_schedule_shortlist import FakeWriter

TODAY = date(2026, 12, 21)
EVALUATOR = {"X-User-Id": "eval-1", "X-User-Role": "internal_evaluator"}
ASSESSOR_LOTFI = {"X-User-Id": "asr-lotfi", "X-User-Role": "assessor"}
ASSESSOR_AMEL = {"X-User-Id": "asr-amel", "X-User-Role": "assessor"}
ASSESSOR_MEHDI = {"X-User-Id": "asr-mehdi", "X-User-Role": "assessor"}


def act(name, args=None, n=0):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args or {}, "id": f"c{n}"}])


EVALUATION = [
    act("ask_evaluation_plan_agent", {"instruction": "Définis quoi évaluer."}),
    act("get_shortlist"), act("get_grid"),
    act("report", {"criteria": ["Architecture", "PostgreSQL"], "notes": "Grille complète."}),
]
STAFFING = [
    act("ask_staffing_agent", {"instruction": "Choisis les évaluateurs par critère."}),
    act("find_assessors", {"skill": "Architecture"}), act("find_assessors", {"skill": "PostgreSQL"}),
    act("get_workload"),
    act("report", {"pools": [{"criterion": "Architecture", "assessor_ids": ["asr-amel", "asr-yacine"],
                              "reason": "Mehdi est très chargé"},
                             {"criterion": "PostgreSQL", "assessor_ids": ["asr-lotfi"]}],
                   "excluded": [{"assessor_id": "asr-mehdi", "reason": "6 entretiens cette semaine"}],
                   "notes": "Lotfi est le seul évaluateur PostgreSQL."}),
]
SCHEDULING_FULL = [
    act("ask_scheduling_agent", {"instruction": "Propose le planning de la semaine demandée."}),
    act("get_availability"), act("propose_slots", {"weeks": 1}),
    act("propose_slots", {"application_ids": ["APP-213", "APP-214"], "weeks": 2}),
    act("mark_to_contact", {"application_ids": ["APP-215"], "reason": "disponible uniquement le soir"}),
    act("check_plan"),
    act("report", {"summary": "4 entretiens placés, Candidat M à contacter.",
                   "trade_offs": ["K et L la semaine suivante"]}),
]
SUBMIT = [act("submit_for_approval", {"message": "Planning prêt."})]


@pytest.fixture
def make(tmp_path):
    def _make(replies=None, model_factory=None):
        db = str(tmp_path / "m.db")
        init_db(db)
        backend = MockBackendClient(db, today=TODAY)
        model = ScriptedModel(replies or [])
        app = create_app(settings=Settings(sqlite_path=db, backend_mode="mock", groq_api_key=""),
                         llm=FakeLLM(), backend=backend, chat_model_factory=model_factory or (lambda: model),
                         kit_writer_factory=FakeWriter, today=lambda: TODAY)
        return TestClient(app), model, backend
    return _make


def start(client, **body):
    return client.post("/orchestrations", headers=EVALUATOR, json={"recruitment": "backend", **body}).json()


def test_team_of_agents_plans_then_executes_after_approval(make):
    client, model, backend = make(EVALUATION + STAFFING + SCHEDULING_FULL + SUBMIT)
    out = start(client)
    assert out["status"] == "ready", out
    card = out["card"]
    assert model.replies == []  # the whole script was played: every agent did its part

    trace = "\n".join(card["trace"])
    for expected in ["→ Superviseur → Agent plan d'évaluation", "→ Superviseur → Agent staffing",
                     "→ Superviseur → Agent planification", "· Agent planification · propose_slots",
                     "✓ Contrôle automatique : planning valide"]:
        assert expected in trace, expected
    rows = {r["label"].split(" ·")[0]: r for r in card["rows"]}
    assert rows["Candidat I"]["after"].startswith("mar. 29/12 09:00 · Amel (Architecture), Lotfi (PostgreSQL)")
    assert rows["Candidat L"]["after"].startswith("dim. 03/01 10:00 · Yacine")
    assert rows["Candidat M"]["kind"] == "needs_candidate_input"
    assert backend.list_notifications() == []  # nothing before the click

    done = client.post(f"/actions/{card['action_id']}/confirm", headers=EVALUATOR).json()
    assert done["status"] == "executed"
    run = client.get(f"/orchestrations/{out['run_id']}", headers=EVALUATOR).json()
    assert run["workflow"] == "orchestrated_shortlist" and run["status"] == "completed"


def test_validator_sends_the_supervisor_back_until_the_plan_is_complete(make):
    scheduling_partial = [
        act("ask_scheduling_agent", {"instruction": "Propose le planning."}),
        act("get_availability"), act("propose_slots", {"weeks": 1}),
        act("report", {"summary": "2 placés, 3 sans créneau.", "unresolved": ["APP-213", "APP-214", "APP-215"]}),
    ]
    early_submit = [act("submit_for_approval", {"message": "Voilà."}, 1)]
    fix = [
        act("ask_scheduling_agent", {"instruction": "Trouve une alternative pour K, L et M."}, 2),
        act("propose_slots", {"application_ids": ["APP-213", "APP-214"], "weeks": 2}, 3),
        act("mark_to_contact", {"application_ids": ["APP-215"], "reason": "soirée uniquement"}, 4),
        act("report", {"summary": "Alternatives trouvées."}, 5),
        act("submit_for_approval", {"message": "Corrigé."}, 6),
    ]
    client, model, _ = make(EVALUATION + STAFFING + scheduling_partial + early_submit + fix)
    out = start(client)
    assert out["status"] == "ready"
    trace = "\n".join(out["card"]["trace"])
    rejected = trace.index("✗ Contrôle automatique : 3 problème(s)")
    fixed = trace.index("Superviseur → Agent planification : Trouve une alternative pour K, L et M.")
    accepted = trace.index("✓ Contrôle automatique : planning valide")
    assert rejected < fixed < accepted  # rejected, sent back to the right agent, then accepted
    assert len(out["card"]["rows"]) == 5


def test_code_corrects_what_a_specialist_gets_wrong(make, tmp_path):
    client, model, backend = make()
    ctx = RunContext(user=UserContext(user_id="eval-1", role=Role.internal_evaluator), backend=backend,
                     params={"recruitment_id": "REC-2026-024", "job_title": "Développeur Backend",
                             "week_start": "2026-12-28", "duration_minutes": None, "with_kits": True},
                     state={}, today=TODAY, run_id="run_test", deadline=time.monotonic() + 60)
    model.replies = [
        act("report", {"criteria": ["Architecture", "Cuisine"], "duration_minutes": 500}),   # plan agent
        act("report", {"pools": [{"criterion": "Architecture", "assessor_ids": ["asr-samia", "asr-amel"]},
                                 {"criterion": "PostgreSQL", "assessor_ids": []}]}),          # staffing agent
    ]
    crew = ShortlistCrew(ctx, lambda: model)
    plan = crew.ask_evaluation_plan(DelegateArgs(instruction="go"))
    assert ctx.state["criteria"] == ["Architecture"]                    # criterion outside the grid dropped
    assert ctx.state["duration"] == 60                                  # invalid duration refused
    assert any("Cuisine" in c for c in plan["checks"])
    staffing = crew.ask_staffing(DelegateArgs(instruction="go"))
    assert ctx.state["qualified"] == {"Architecture": ["asr-amel"]}     # Samia is not qualified: removed
    assert any("non qualifiés" in c for c in staffing["checks"])


def test_empty_pool_is_refilled_with_the_qualified_assessors(make):
    client, model, backend = make()
    ctx = RunContext(user=UserContext(user_id="eval-1", role=Role.internal_evaluator), backend=backend,
                     params={"recruitment_id": "REC-2026-024", "job_title": "x", "week_start": "2026-12-28"},
                     state={}, today=TODAY, run_id="run_t2", deadline=time.monotonic() + 60)
    model.replies = [act("report", {"criteria": ["Architecture", "PostgreSQL"]}),
                     act("report", {"pools": [{"criterion": "Architecture", "assessor_ids": ["asr-amel"]}]})]
    crew = ShortlistCrew(ctx, lambda: model)
    crew.ask_evaluation_plan(DelegateArgs(instruction="go"))
    crew.ask_staffing(DelegateArgs(instruction="go"))
    assert ctx.state["qualified"]["PostgreSQL"] == ["asr-lotfi"]  # never leave a criterion without assessors


def test_fallback_to_the_code_planner_when_the_model_is_down(make):
    def broken():
        raise RuntimeError("provider down")
    client, _, _ = make(model_factory=broken)
    out = start(client)
    assert out["status"] == "ready"
    trace = "\n".join(out["card"]["trace"])
    assert "↯ Les agents n'ont pas abouti" in trace and "↻" in trace  # the code planner replanned by itself
    run = client.get(f"/orchestrations/{out['run_id']}", headers=EVALUATOR).json()
    assert run["workflow"] == "schedule_shortlist"


def test_supervisor_that_loops_is_stopped_and_replaced(make):
    loop = [act("ask_staffing_agent", {"instruction": "même chose"}, n) for n in range(5)]
    client, _, _ = make(loop)
    out = start(client)
    assert out["status"] == "ready" and "↯ Les agents n'ont pas abouti" in "\n".join(out["card"]["trace"])


def test_each_assessor_gets_only_the_questions_for_their_criteria(make):
    client, _, _ = make(EVALUATION + STAFFING + SCHEDULING_FULL + SUBMIT)
    card = start(client)["card"]
    assert client.get("/assessor/interview-kits", headers=ASSESSOR_LOTFI).json() == []  # before approval
    client.post(f"/actions/{card['action_id']}/confirm", headers=EVALUATOR)

    lotfi = client.get("/assessor/interview-kits", headers=ASSESSOR_LOTFI).json()
    assert len(lotfi) == 4  # Lotfi sits in the 4 interviews (only PostgreSQL assessor)
    assert all(q["criterion"] == "PostgreSQL" for k in lotfi for q in k["questions"])
    amel = client.get("/assessor/interview-kits", headers=ASSESSOR_AMEL).json()
    assert amel and all(q["criterion"] == "Architecture" for k in amel for q in k["questions"])
    assert client.get("/assessor/interview-kits", headers=ASSESSOR_MEHDI).json() == []  # not in these interviews
    assert client.get("/assessor/interview-kits", headers=EVALUATOR).status_code == 403


def test_assessor_asks_the_chat_for_their_questions(make):
    client, model, _ = make(EVALUATION + STAFFING + SCHEDULING_FULL + SUBMIT)
    card = start(client)["card"]
    client.post(f"/actions/{card['action_id']}/confirm", headers=EVALUATOR)
    model.replies = [act("get_my_interview_kits", {"candidate": "Candidat I"}),
                     AIMessage(content="Voici vos questions.")]
    turn = client.post("/assistant/conversations", headers=ASSESSOR_LOTFI,
                       json={"message": "Quelles questions pour Candidat I ?"}).json()
    assert turn["steps"] == [{"tool": "get_my_interview_kits", "status": "ok", "summary": "1 kit(s)"}]


def test_who_can_start_the_orchestrator(make):
    client, _, _ = make()
    for headers in (ASSESSOR_LOTFI, {"X-User-Id": "mgr-1", "X-User-Role": "manager"}):
        assert client.post("/orchestrations", headers=headers, json={"recruitment": "backend"}).status_code == 403
    other = {"X-User-Id": "rec-2", "X-User-Role": "recruiter"}
    assert client.post("/orchestrations", headers=other, json={"recruitment": "backend"}).json()["status"] \
        == "not_found"
