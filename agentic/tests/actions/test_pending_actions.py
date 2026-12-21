from datetime import date, timedelta

import pytest

from app.actions.registry import build_actions
from app.core.exceptions import NotFoundError
from app.core.permissions import Role, UserContext
from app.database.connection import init_db
from app.runtime.action_service import ActionService
from app.runtime.pending import PendingActionStore
from app.schemas.actions import ActionStatus
from app.tools import mock_data
from app.tools.backend_client import MockBackendClient

TODAY = date(2026, 12, 21)
TUESDAY = (mock_data.next_monday(TODAY) + timedelta(days=1)).isoformat()
EVALUATOR = UserContext(user_id="eval-1", role=Role.internal_evaluator)
RECRUITER = UserContext(user_id="rec-1", role=Role.recruiter)
ASSESSOR = UserContext(user_id="asr-mehdi", role=Role.assessor)
TYPE = "reschedule_after_withdrawal"
FULL = {"assessor": "Mehdi", "date": TUESDAY, "start_time": "13:00", "end_time": "17:00", "reason": "visite client"}


@pytest.fixture
def env(tmp_path):
    db = str(tmp_path / "t.db")
    init_db(db)
    backend = MockBackendClient(db, today=TODAY)
    return ActionService(PendingActionStore(db), backend, build_actions()), backend


def candidate_messages(backend):
    return [n for n in backend.list_notifications() if n["kind"].startswith("candidate_")]


def test_missing_information_is_collected_across_messages(env):
    service, _ = env
    first = service.prepare(EVALUATOR, "conv-1", TYPE, {"assessor": "Mehdi"})
    assert first.status == "missing"
    assert any("jour" in m for m in first.missing) and any("motif" in m for m in first.missing)
    second = service.prepare(EVALUATOR, "conv-1", TYPE, {"date": TUESDAY, "start_time": "13:00", "reason": "malade"})
    assert second.status == "ready"  # "Mehdi" was kept from the first message
    assert second.card.action_id and len(second.card.rows) == 3


def test_role_without_the_action_is_refused(env):
    service, _ = env
    assert service.prepare(ASSESSOR, "conv-1", TYPE, FULL).status == "forbidden"


def test_confirm_executes_once_with_one_message_per_candidate(env):
    service, backend = env
    card = service.prepare(EVALUATOR, "conv-1", TYPE, FULL).card
    first = service.confirm(EVALUATOR, card.action_id)
    assert first.status == ActionStatus.executed
    second = service.confirm(EVALUATOR, card.action_id)  # double click
    assert second.status == ActionStatus.executed and second.message == first.message
    messages = candidate_messages(backend)
    assert len(messages) == 3 and len({m["recipient"] for m in messages}) == 3
    moved = {i.interview_id: i for i in backend.get_interviews(EVALUATOR)}
    assert moved["INT-101"].assessors[0].assessor_id == "asr-amel"
    assert moved["INT-101"].candidate_confirmed is True        # same slot: confirmation kept
    assert moved["INT-105"].candidate_confirmed is False       # new slot: must confirm again
    assert moved["INT-108"].assessors[0].assessor_id == "asr-mehdi"  # other recruitment untouched


def test_nothing_happens_before_confirm(env):
    service, backend = env
    service.prepare(EVALUATOR, "conv-1", TYPE, FULL)
    assert backend.list_notifications() == []
    assert all(i.version == 1 for i in backend.get_interviews(EVALUATOR))


def test_cancel_then_confirm_does_nothing(env):
    service, backend = env
    card = service.prepare(EVALUATOR, "conv-1", TYPE, FULL).card
    assert service.cancel(EVALUATOR, card.action_id).status == ActionStatus.cancelled
    assert service.confirm(EVALUATOR, card.action_id).status == ActionStatus.cancelled
    assert backend.list_notifications() == []


def test_expired_proposal_cannot_be_confirmed(env):
    service, backend = env
    service.ttl = timedelta(seconds=-1)
    card = service.prepare(EVALUATOR, "conv-1", TYPE, FULL).card
    assert service.confirm(EVALUATOR, card.action_id).status == ActionStatus.expired
    assert backend.list_notifications() == []


def test_second_role_gets_stale_after_first_approves(env):
    """Spec R12: evaluator and recruiter both prepare a fix; once one approves, the other can't."""
    service, backend = env
    evaluator_card = service.prepare(EVALUATOR, "conv-e", TYPE, FULL).card
    recruiter_card = service.prepare(RECRUITER, "conv-r", TYPE, FULL).card
    assert service.confirm(RECRUITER, recruiter_card.action_id).status == ActionStatus.executed
    late = service.confirm(EVALUATOR, evaluator_card.action_id)
    assert late.status == ActionStatus.stale
    assert len(candidate_messages(backend)) == 3  # not 6


def test_new_proposal_replaces_the_old_one(env):
    service, _ = env
    old = service.prepare(EVALUATOR, "conv-1", TYPE, FULL).card
    new = service.prepare(EVALUATOR, "conv-1", TYPE, {**FULL, "start_time": "15:00"}).card
    assert new.action_id != old.action_id and len(new.rows) == 2
    assert service.confirm(EVALUATOR, old.action_id).status == ActionStatus.superseded


def test_someone_else_cannot_see_or_confirm_my_action(env):
    service, _ = env
    card = service.prepare(EVALUATOR, "conv-1", TYPE, FULL).card
    with pytest.raises(NotFoundError):
        service.confirm(RECRUITER, card.action_id)


def test_unknown_assessor_and_bad_time(env):
    service, _ = env
    assert service.prepare(EVALUATOR, "c", TYPE, {**FULL, "assessor": "Zorro"}).status == "not_found"
    assert service.prepare(EVALUATOR, "c2", TYPE, {**FULL, "start_time": "18:00"}).status == "invalid"


def test_nothing_to_do_outside_the_users_recruitments(env):
    service, _ = env
    other = UserContext(user_id="rec-2", role=Role.recruiter)  # works on REC-2026-021 only
    out = service.prepare(other, "c", TYPE, {**FULL, "start_time": "15:00"})
    assert out.status == "nothing_to_do"  # INT-108 is at 13:00, outside 15-17
