"""Schedule the shortlist: plan, pause, approve, create, kits. Mock data scenario described in mock_data.py."""

from datetime import date, datetime

import pytest

from app.actions.registry import build_actions
from app.core.permissions import Role, UserContext
from app.database.connection import init_db
from app.orchestration.engine import Engine, RunStatus, RunStore
from app.orchestration.kits import KitDraft, KitQuestion
from app.orchestration.shortlist import ShortlistScheduling
from app.runtime.action_service import ActionService
from app.runtime.pending import PendingActionStore
from app.schemas.actions import ActionStatus
from app.schemas.scheduling import AssessorSeat, Interview
from app.tools.backend_client import MockBackendClient

TODAY = date(2026, 12, 21)  # Monday: "next week" = Sunday 27/12 to Thursday 31/12
EVALUATOR = UserContext(user_id="eval-1", role=Role.internal_evaluator)
RECRUITER = UserContext(user_id="rec-1", role=Role.recruiter)
OTHER_RECRUITER = UserContext(user_id="rec-2", role=Role.recruiter)
ASSESSOR = UserContext(user_id="asr-mehdi", role=Role.assessor)
TYPE = "schedule_shortlist"


class FakeWriter:
    """Answers like the model would, with a few mistakes the checks must catch."""

    def __init__(self, fail_for=()):
        self.fail_for = set(fail_for)
        self.calls = []

    def write(self, candidate, criteria, job_title):
        self.calls.append(candidate.application_id)
        if candidate.application_id in self.fail_for:
            raise TimeoutError("slow model")
        return KitDraft(summary=f"Profil {candidate.candidate_label}.", focus_points=["Vérifier PostgreSQL"],
                        questions=[KitQuestion(criterion=c, question=f"Q{n} sur {c} ?", look_for="exemples")
                                   for c in criteria for n in (1, 2)]
                        + [KitQuestion(criterion="Cuisine", question="Hors sujet ?"),
                           KitQuestion(criterion=criteria[0], question="Êtes-vous mariée ?")])


@pytest.fixture
def env(tmp_path):
    def _make(writer=None):
        db = str(tmp_path / "s.db")
        init_db(db)
        backend = MockBackendClient(db, today=TODAY)
        writer = writer or FakeWriter()
        engine = Engine(RunStore(db), backend, {"schedule_shortlist": ShortlistScheduling(lambda: writer)},
                        today=lambda: TODAY)
        service = ActionService(PendingActionStore(db), backend, build_actions(engine, lambda: TODAY))
        return service, backend, engine, writer
    return _make


def interviews_of(backend, recruitment="REC-2026-024", created_only=True):
    return [i for i in backend.get_interviews(EVALUATOR)
            if i.recruitment_id == recruitment and (not created_only or i.interview_id.startswith("INT-")
                                                     and i.status == "proposed")]


def test_plan_with_replan_and_nothing_changed_before_approval(env):
    service, backend, _, writer = env()
    out = service.prepare(EVALUATOR, "c1", TYPE, {"recruitment": "développeur backend"})
    assert out.status == "ready"
    card = out.card
    rows = {r.label.split(" ·")[0]: r for r in card.rows}
    assert rows["Candidat I"].after.startswith("mar. 29/12 09:00 · Amel (Architecture), Lotfi (PostgreSQL)")
    assert rows["Candidat J"].after.startswith("mar. 29/12 10:00")
    assert rows["Candidat K"].after.startswith("dim. 03/01 09:00") and rows["Candidat K"].note == "semaine suivante"
    assert rows["Candidat L"].after.startswith("dim. 03/01 10:00 · Yacine")
    assert rows["Candidat M"].kind == "needs_candidate_input"
    assert any(line.startswith("↻") for line in card.trace)          # the replan is visible
    assert any("Lotfi absent dim. 27/12, lun. 28/12, mer. 30/12, jeu. 31/12" in line for line in card.trace)
    assert card.summary.startswith("Semaine du dim. 27/12")
    assert card.details_url.startswith("/orchestrations/run_")
    # nothing created, nobody notified, no kit generated yet
    assert interviews_of(backend) == [] and backend.list_notifications() == [] and writer.calls == []


def test_approval_creates_interviews_notifies_assessors_and_builds_kits(env):
    service, backend, engine, writer = env()
    card = service.prepare(EVALUATOR, "c1", TYPE, {"recruitment": "REC-2026-024"}).card
    outcome = service.confirm(EVALUATOR, card.action_id)
    assert outcome.status == ActionStatus.executed

    created = interviews_of(backend)
    assert len(created) == 4 and all(not i.candidate_confirmed for i in created)
    notified = backend.list_notifications()
    assert {n["recipient"] for n in notified} == {"asr-amel", "asr-lotfi", "asr-yacine"}
    assert not any(n["kind"].startswith("candidate_") for n in notified)  # candidates: item 3, with confirmation

    run = engine.store.get(card.details_url.rsplit("/", 1)[1], EVALUATOR.user_id)
    assert run.status == RunStatus.completed
    kits = {k["candidate_label"]: k for k in run.state["kits"]}
    assert len(kits) == 5 and all(k["generated_by"] == "ai" for k in kits.values())
    assert kits["Candidat I"]["interview_id"] and kits["Candidat M"]["interview_id"] is None
    questions = kits["Candidat I"]["questions"]
    assert {q["criterion"] for q in questions} == {"Architecture", "PostgreSQL"}   # off-topic criterion dropped
    assert not any("mariée" in q["question"] for q in questions)                  # personal question dropped
    assert "question personnelle" in kits["Candidat I"]["note"]

    again = service.confirm(EVALUATOR, card.action_id)  # double click
    assert again.status == ActionStatus.executed and len(interviews_of(backend)) == 4


def test_no_conflict_after_approval(env):
    from app.scheduling.conflicts import find_conflicts
    service, backend, _, _ = env()
    card = service.prepare(EVALUATOR, "c1", TYPE, {"recruitment": "backend"}).card
    service.confirm(EVALUATOR, card.action_id)
    assert find_conflicts(backend.get_interviews(EVALUATOR)) == []
    lotfi_tuesday = [i for i in backend.get_interviews(EVALUATOR) if i.start.date() == date(2026, 12, 29)
                     and any(s.assessor_id == "asr-lotfi" for s in i.assessors)]
    assert len(lotfi_tuesday) == 3  # the daily limit is respected


def test_second_request_after_approval_has_nothing_to_create(env):
    service, _, _, _ = env()
    card = service.prepare(EVALUATOR, "c1", TYPE, {"recruitment": "backend"}).card
    service.confirm(EVALUATOR, card.action_id)
    again = service.prepare(EVALUATOR, "c2", TYPE, {"recruitment": "backend"})
    assert again.status == "nothing_to_do" and "Candidat M" in again.message and again.card is None


def test_data_changed_before_the_click_means_stale(env):
    service, backend, engine, _ = env()
    card = service.prepare(EVALUATOR, "c1", TYPE, {"recruitment": "backend"}).card
    # meanwhile someone books Lotfi on Tuesday at 9:00
    blocker = Interview(interview_id="INT-999", recruitment_id="REC-2026-024", application_id="APP-999",
                        candidate_label="Autre", start=datetime(2026, 12, 29, 9), end=datetime(2026, 12, 29, 10),
                        assessors=[AssessorSeat(assessor_id="asr-lotfi", criteria=["PostgreSQL"])])
    backend.create_interviews(RECRUITER, [blocker], idempotency_key="other")
    outcome = service.confirm(EVALUATOR, card.action_id)
    assert outcome.status == ActionStatus.stale
    assert interviews_of(backend) == []  # nothing from the stale plan was created
    run = engine.store.get(card.details_url.rsplit("/", 1)[1], EVALUATOR.user_id)
    assert run.status == RunStatus.stale


def test_cancel_creates_nothing(env):
    service, backend, _, _ = env()
    card = service.prepare(EVALUATOR, "c1", TYPE, {"recruitment": "backend"}).card
    service.cancel(EVALUATOR, card.action_id)
    assert service.confirm(EVALUATOR, card.action_id).status == ActionStatus.cancelled
    assert interviews_of(backend) == []


def test_slow_or_failing_model_falls_back_to_template_kits(env):
    service, _, engine, _ = env(FakeWriter(fail_for={"APP-212"}))
    card = service.prepare(EVALUATOR, "c1", TYPE, {"recruitment": "backend"}).card
    assert service.confirm(EVALUATOR, card.action_id).status == ActionStatus.executed
    run = engine.store.get(card.details_url.rsplit("/", 1)[1], EVALUATOR.user_id)
    kits = {k["candidate_label"]: k for k in run.state["kits"]}
    assert kits["Candidat J"]["generated_by"] == "template"
    assert kits["Candidat J"]["questions"][0]["question"].startswith("Describe")  # CV in English


def test_no_kits_when_not_wanted(env):
    service, _, engine, writer = env()
    card = service.prepare(EVALUATOR, "c1", TYPE, {"recruitment": "backend", "with_kits": False}).card
    service.confirm(EVALUATOR, card.action_id)
    run = engine.store.get(card.details_url.rsplit("/", 1)[1], EVALUATOR.user_id)
    assert "kits" not in run.state and writer.calls == []


def test_access_rules(env):
    service, _, _, _ = env()
    assert service.prepare(ASSESSOR, "c", TYPE, {"recruitment": "backend"}).status == "forbidden"
    hidden = service.prepare(OTHER_RECRUITER, "c", TYPE, {"recruitment": "backend"})
    assert hidden.status == "not_found" and hidden.options == ["Data Analyst (REC-2026-021)"]
    empty = service.prepare(OTHER_RECRUITER, "c", TYPE, {"recruitment": "data analyst"})
    assert empty.status == "nothing_to_do"


def test_input_checks(env):
    service, _, _, _ = env()
    assert service.prepare(EVALUATOR, "a", TYPE, {}).status == "missing"
    assert service.prepare(EVALUATOR, "b", TYPE, {"recruitment": "backend", "week_start": "2026-12-01"}
                           ).status == "invalid"
    assert service.prepare(EVALUATOR, "c", TYPE, {"recruitment": "backend", "duration_minutes": 500}
                           ).status == "invalid"
    shorter = service.prepare(EVALUATOR, "d", TYPE, {"recruitment": "backend", "duration_minutes": 45})
    assert "45 min" in shorter.card.summary


def test_week_given_as_any_day_starts_on_its_sunday(env):
    service, _, _, _ = env()
    out = service.prepare(EVALUATOR, "c", TYPE, {"recruitment": "backend", "week_start": "2027-01-06"})
    assert out.status == "ready" and out.card.summary.startswith("Semaine du dim. 03/01")


def test_algerian_working_week():
    from app.scheduling.availability import week_start_of, within_working_hours, working_days
    assert week_start_of(date(2027, 1, 6)) == date(2027, 1, 3)                  # Wednesday -> its Sunday
    assert week_start_of(date(2027, 1, 3)) == date(2027, 1, 3)                  # a Sunday is its own start
    assert [d.weekday() for d in working_days(date(2027, 1, 1), 5)] == [6, 0, 1, 2, 3]  # Fri, Sat skipped
    assert within_working_hours(datetime(2027, 1, 3, 9), datetime(2027, 1, 3, 10))       # Sunday ok
    assert not within_working_hours(datetime(2027, 1, 1, 9), datetime(2027, 1, 1, 10))   # Friday never
    assert not within_working_hours(datetime(2027, 1, 2, 9), datetime(2027, 1, 2, 10))   # Saturday never
