from datetime import date, datetime, time, timedelta

from app.scheduling.conflicts import find_conflicts
from app.scheduling.rescheduler import plan_withdrawal
from app.schemas.scheduling import (
    Assessor,
    CandidatePreference,
    ChangeKind,
    Interview,
    Unavailability,
)
from app.tools import mock_data

MONDAY = mock_data.next_monday(date(2026, 12, 21))
TUESDAY = MONDAY + timedelta(days=1)
INTERVIEWS = [Interview.model_validate(i) for i in mock_data.build_interviews(MONDAY)]
ASSESSORS = [Assessor.model_validate(a) for a in mock_data.ASSESSORS]
UNAVAILABLE = [Unavailability.model_validate(u) for u in mock_data.build_unavailability(MONDAY)]
PREFS = {p["application_id"]: CandidatePreference.model_validate(p) for p in mock_data.CANDIDATE_PREFERENCES}
MEHDI = ASSESSORS[0]


def plan(allowed=frozenset({"REC-2026-024"}), unavailable=UNAVAILABLE, start=13, end=17):
    return plan_withdrawal(MEHDI, datetime.combine(TUESDAY, time(start)), datetime.combine(TUESDAY, time(end)),
                           "visite client", INTERVIEWS, ASSESSORS, unavailable, PREFS, set(allowed))


def by_id(p):
    return {c.interview_id: c for c in p.changes}


def test_least_disruption_order():
    changes = by_id(plan())
    assert set(changes) == {"INT-101", "INT-102", "INT-105"}  # 103 is in the morning, 108 is another recruitment
    assert changes["INT-101"].kind == ChangeKind.substitute
    assert changes["INT-101"].substitute_assessor_id == "asr-amel"   # Yacine is busy at 14:00
    assert changes["INT-102"].kind == ChangeKind.substitute
    assert changes["INT-102"].substitute_assessor_id == "asr-yacine"  # Amel is in training 15-17
    assert changes["INT-105"].kind == ChangeKind.new_slot             # nobody free at 15:00
    # Candidate E prefers mornings; Mehdi is busy Wednesday 09:00, so Wednesday 10:00.
    assert changes["INT-105"].after.start == datetime.combine(TUESDAY + timedelta(days=1), time(10))
    assert changes["INT-105"].after.assessor_names == ["Mehdi"]


def test_only_the_users_recruitments_are_touched():
    changes = by_id(plan(allowed={"REC-2026-021"}))
    assert set(changes) == {"INT-108"}
    assert changes["INT-108"].substitute_assessor_id == "asr-yacine"  # the only other Python assessor


def test_applying_the_plan_creates_no_double_booking():
    result = {i.interview_id: i.model_copy(deep=True) for i in INTERVIEWS}
    for c in plan().changes:
        interview = result[c.interview_id]
        if c.kind == ChangeKind.substitute:
            for seat in interview.assessors:
                if seat.assessor_id == "asr-mehdi":
                    seat.assessor_id = c.substitute_assessor_id
        elif c.kind == ChangeKind.new_slot:
            interview.start, interview.end = c.after.start, c.after.end
    assert find_conflicts(list(result.values())) == []


def test_nothing_possible_means_ask_the_candidate():
    week = [Unavailability(assessor_id=a.assessor_id, start=datetime.combine(MONDAY, time(0)),
                           end=datetime.combine(MONDAY + timedelta(days=14), time(0))) for a in ASSESSORS]
    changes = plan(unavailable=week).changes
    assert changes and all(c.kind == ChangeKind.needs_candidate_input for c in changes)
    assert all(c.after is None for c in changes)


def test_conflict_detector_finds_double_booking():
    a, b = INTERVIEWS[0].model_copy(deep=True), INTERVIEWS[1].model_copy(deep=True)
    b.start, b.end = a.start, a.end
    assert any("asr-mehdi" in p for p in find_conflicts([a, b]))
