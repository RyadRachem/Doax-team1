"""Pure rules: working hours, availability coverage, suggestion ranking, compatible slots,
permission helper. No database."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.models import Role
from app.services import scheduling as sch
from app.services.permissions import PERMISSIONS, can, require_permission

TZ = ZoneInfo("Africa/Algiers")
SUNDAY = datetime(2027, 1, 3, tzinfo=TZ)  # a Sunday
TUESDAY = SUNDAY + timedelta(days=2)


def at(day: datetime, h: int, m: int = 0) -> datetime:
    return day.replace(hour=h, minute=m)


def facts(name, level, avail=None, busy=None, load=0, uid=None):
    return sch.AssessorFacts(
        user_id=uid or hash(name) % 1000,
        public_id=f"usr_{name}",
        full_name=name,
        level=level,
        availability=avail if avail is not None else [(at(TUESDAY, 8), at(TUESDAY, 17))],
        busy=busy or [],
        week_load=load,
    )


# ---- working hours ----


@pytest.mark.parametrize(
    ("start", "minutes", "ok"),
    [
        (at(SUNDAY, 8, 30), 60, True),  # Sunday is a working day
        (at(TUESDAY, 15, 30), 60, True),  # ends exactly at 16:30
        (at(TUESDAY, 16), 60, False),  # ends after 16:30
        (at(TUESDAY, 8), 60, False),  # starts before 08:30
        (at(SUNDAY + timedelta(days=5), 10), 60, False),  # Friday
        (at(SUNDAY + timedelta(days=6), 10), 60, False),  # Saturday
    ],
)
def test_working_hours(start, minutes, ok):
    assert sch.within_working_hours(start, start + timedelta(minutes=minutes)) is ok


def test_adjacent_slots_merge_to_cover_a_longer_interview():
    av = [(at(TUESDAY, 8), at(TUESDAY, 10)), (at(TUESDAY, 10), at(TUESDAY, 12))]
    assert sch.covers(av, at(TUESDAY, 9), at(TUESDAY, 11))
    assert not sch.covers([(at(TUESDAY, 8), at(TUESDAY, 10))], at(TUESDAY, 9), at(TUESDAY, 11))


def test_subtract_splits_a_slot():
    out = sch.subtract([(at(TUESDAY, 8), at(TUESDAY, 17))], at(TUESDAY, 12), at(TUESDAY, 17))
    assert out == [(at(TUESDAY, 8), at(TUESDAY, 12))]


def test_week_starts_on_sunday():
    start, end = sch.week_bounds(at(TUESDAY, 10))
    assert start == at(SUNDAY, 0) and end == at(SUNDAY + timedelta(days=7), 0)


# ---- suggestions ----


def test_ranking_by_level_then_workload_then_name():
    s, e = at(TUESDAY, 10), at(TUESDAY, 11)
    eligible, excluded = sch.rank_suggestions(
        [
            facts("Bilal", 4, load=1),
            facts("Amina", 4, load=1),
            facts("Chafia", 4, load=0),
            facts("Dalia", 5, load=3),
        ],
        "SQL",
        s,
        e,
    )
    assert [x.facts.full_name for x in eligible] == ["Dalia", "Chafia", "Amina", "Bilal"]
    assert excluded == []
    assert "Niveau 5/5 en « SQL »" in eligible[0].reasons
    assert "3 entretien(s) cette semaine" in eligible[0].reasons


def test_ineligible_assessors_are_excluded_with_the_reason():
    s, e = at(TUESDAY, 10), at(TUESDAY, 11)
    eligible, excluded = sch.rank_suggestions(
        [
            facts("NoSkill", None),
            facts("Away", 5, avail=[(at(TUESDAY, 13), at(TUESDAY, 17))]),
            facts("Busy", 5, busy=[(at(TUESDAY, 10, 30), at(TUESDAY, 11, 30), "int_x")]),
            facts("Ok", 1),
        ],
        "SQL",
        s,
        e,
    )
    assert [x.facts.full_name for x in eligible] == ["Ok"]
    reasons = {x.facts.full_name: " | ".join(x.reasons) for x in excluded}
    assert "Ne possède pas la compétence" in reasons["NoSkill"]
    assert "Indisponible" in reasons["Away"]
    assert "Déjà en entretien de 10:30 à 11:30" in reasons["Busy"]


def test_ranking_is_deterministic():
    s, e = at(TUESDAY, 10), at(TUESDAY, 11)
    people = [facts(n, 3, load=0) for n in ("Zoé", "Ali", "Mia")]
    first = [x.facts.full_name for x in sch.rank_suggestions(people, "x", s, e)[0]]
    again = [x.facts.full_name for x in sch.rank_suggestions(people[::-1], "x", s, e)[0]]
    assert first == again == ["Ali", "Mia", "Zoé"]


# ---- compatible slots ----


def test_slots_are_the_intersection_minus_bookings_inside_working_hours():
    a = [(at(TUESDAY, 8), at(TUESDAY, 12))]
    b = [(at(TUESDAY, 9), at(TUESDAY, 17))]
    slots = sch.compatible_slots(
        availabilities=[a, b],
        busy=[[(at(TUESDAY, 9), at(TUESDAY, 10))], []],
        candidate_busy=[(at(TUESDAY, 11), at(TUESDAY, 11, 30))],
        duration_minutes=60,
        start_from=at(TUESDAY, 0),
    )
    # 9-12 common; 9-10 booked for A; candidate busy 11-11:30 -> only 10:00-11:00 fits
    assert slots == [(at(TUESDAY, 10), at(TUESDAY, 11))]


def test_slots_skip_non_working_days_and_respect_the_limit():
    week = [(at(SUNDAY, 0), at(SUNDAY + timedelta(days=7), 0))]
    slots = sch.compatible_slots(
        availabilities=[week],
        busy=[[]],
        candidate_busy=[],
        duration_minutes=60,
        start_from=at(SUNDAY, 0),
        limit=100,
    )
    days = {s.astimezone(TZ).weekday() for s, _ in slots}
    assert days <= sch.WORKING_DAYS and 4 not in days and 5 not in days
    assert all(sch.within_working_hours(s, e) for s, e in slots)
    assert (
        len(
            sch.compatible_slots(
                availabilities=[week],
                busy=[[]],
                candidate_busy=[],
                duration_minutes=60,
                start_from=at(SUNDAY, 0),
                limit=3,
            )
        )
        == 3
    )


def test_no_slot_in_the_past():
    av = [(at(TUESDAY, 8), at(TUESDAY, 17))]
    slots = sch.compatible_slots(
        availabilities=[av],
        busy=[[]],
        candidate_busy=[],
        duration_minutes=60,
        start_from=at(TUESDAY, 15, 10),
    )
    assert slots == [(at(TUESDAY, 15, 30), at(TUESDAY, 16, 30))]  # last slot ends at 16:30


# ---- permission helper ----


def test_permission_matrix():
    assert can(Role.INTERNAL_EVALUATOR, "interview.plan")
    assert not can(Role.ASSESSOR, "interview.plan")
    assert can(Role.ASSESSOR, "assessor.evaluate")
    assert not can(Role.INTERNAL_EVALUATOR, "assessor.evaluate")
    # Stage 7 work (interviews, assessors, reminders, messages) stays with the evaluator and the
    # assessors; HR, manager and recruiter read submitted evaluations through stage 8 only.
    stage7 = [a for a in PERMISSIONS if a.split(".")[0] in STAGE7_PREFIXES]
    assert stage7
    for role in (Role.HR, Role.MANAGER, Role.RECRUITER):
        assert not any(can(role, action) for action in stage7), role
    assert can(Role.RECRUITER, "evaluation.read_submitted")
    assert not can(Role.INTERNAL_EVALUATOR, "evaluation.read_submitted")
    # dual validation: both HR and the manager, nobody else
    assert {r for r in Role if can(r, "decision.validate")} == {Role.HR, Role.MANAGER}
    assert {r for r in Role if can(r, "opinion.answer")} == {Role.MANAGER}
    assert {r for r in Role if can(r, "audit.read")} == {Role.HR}
    assert all(can(r, "notification.own") for r in Role)


STAGE7_PREFIXES = (
    "interview",
    "assessor",
    "skill",
    "reschedule_request",
    "candidate_message",
    "reminder",
)


def test_unknown_permission_fails_closed():
    assert not can(Role.HR, "does.not.exist")
    with pytest.raises(ValueError):
        require_permission("does.not.exist")
