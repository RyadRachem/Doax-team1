"""Fix the interviews of an assessor who withdraws. Least disruption first:
  1. a substitute assessor qualified for the same criteria, at the same time (the candidate keeps their slot)
  2. a nearby slot with the same assessors, inside the candidate's preferences
  3. otherwise: ask the candidate for new options
Nothing is saved here: this only builds a plan for the user to confirm.
"""

from datetime import datetime

from app.manager.draft import normalize
from app.scheduling.availability import (
    SLOT_STEP,
    WORK_END,
    WORK_START,
    Calendar,
    overlaps,
    within_preferences,
    working_days,
)
from app.schemas.scheduling import (
    ACTIVE_INTERVIEW_STATUSES,
    Assessor,
    CandidatePreference,
    ChangeKind,
    Interview,
    InterviewSnapshot,
    ReschedulePlan,
    RescheduleChange,
    Unavailability,
)

SEARCH_DAYS = 5  # working days searched for a new slot


def affected_interviews(assessor_id: str, start: datetime, end: datetime, interviews: list[Interview],
                        allowed_recruitments: set[str] | None = None) -> list[Interview]:
    return sorted(
        (i for i in interviews
         if i.status in ACTIVE_INTERVIEW_STATUSES
         and any(s.assessor_id == assessor_id for s in i.assessors)
         and overlaps(start, end, i.start, i.end)
         and (allowed_recruitments is None or i.recruitment_id in allowed_recruitments)),
        key=lambda i: i.start,
    )


def plan_withdrawal(assessor: Assessor, window_start: datetime, window_end: datetime, reason: str,
                    interviews: list[Interview], assessors: list[Assessor], unavailability: list[Unavailability],
                    preferences: dict[str, CandidatePreference],
                    allowed_recruitments: set[str] | None = None) -> ReschedulePlan:
    names = {a.assessor_id: a.name for a in assessors}
    blocked = unavailability + [Unavailability(assessor_id=assessor.assessor_id, start=window_start,
                                               end=window_end, reason=reason)]
    calendar = Calendar(interviews, blocked)
    plan = ReschedulePlan(assessor_id=assessor.assessor_id, assessor_name=assessor.name,
                          window_start=window_start, window_end=window_end, reason=reason)

    for interview in affected_interviews(assessor.assessor_id, window_start, window_end, interviews,
                                         allowed_recruitments):
        seat = next(s for s in interview.assessors if s.assessor_id == assessor.assessor_id)
        before = _snapshot(interview, names)
        common = dict(interview_id=interview.interview_id, expected_version=interview.version,
                      application_id=interview.application_id, candidate_label=interview.candidate_label,
                      candidate_language=interview.candidate_language,
                      candidate_confirmed=interview.candidate_confirmed,
                      withdrawn_assessor_id=assessor.assessor_id, before=before)

        substitute = _find_substitute(interview, seat.criteria, assessor.assessor_id, assessors, calendar)
        if substitute:
            calendar.replace_assessor(interview.interview_id, assessor.assessor_id, substitute.assessor_id)
            after = _snapshot(calendar.interviews[interview.interview_id], names)
            plan.changes.append(RescheduleChange(
                **common, kind=ChangeKind.substitute, substitute_assessor_id=substitute.assessor_id, after=after,
                explanation=f"{substitute.name} évalue aussi {', '.join(seat.criteria)} et est libre à ce créneau."))
            continue

        new_slot = _find_new_slot(interview, calendar, preferences.get(interview.application_id))
        if new_slot:
            calendar.move(interview.interview_id, *new_slot)
            after = _snapshot(calendar.interviews[interview.interview_id], names)
            pref = preferences.get(interview.application_id)
            why = " dans ses préférences" if pref and pref.windows else ""
            plan.changes.append(RescheduleChange(
                **common, kind=ChangeKind.new_slot, after=after,
                explanation=f"Aucun remplaçant qualifié n'est libre ; créneau le plus proche{why} "
                            f"avec les mêmes évaluateurs."))
            continue

        plan.changes.append(RescheduleChange(
            **common, kind=ChangeKind.needs_candidate_input,
            explanation=f"Aucun remplaçant ni créneau commun sur {SEARCH_DAYS} jours ouvrés : "
                        f"le candidat sera invité à proposer ses disponibilités."))
    return plan


def _find_substitute(interview: Interview, criteria: list[str], withdrawn_id: str, assessors: list[Assessor],
                     calendar: Calendar) -> Assessor | None:
    needed = {normalize(c) for c in criteria}
    already = {s.assessor_id for s in interview.assessors}
    candidates = [
        a for a in assessors
        if a.assessor_id != withdrawn_id and a.assessor_id not in already
        and needed <= {normalize(s) for s in a.skills}
        and calendar.assessor_free(a.assessor_id, interview.start, interview.end)
    ]
    # The least busy assessor first, then by name so the result is always the same.
    candidates.sort(key=lambda a: (calendar.workload(a.assessor_id), a.name))
    return candidates[0] if candidates else None


def _find_new_slot(interview: Interview, calendar: Calendar, pref: CandidatePreference | None
                   ) -> tuple[datetime, datetime] | None:
    duration = interview.end - interview.start
    for day in working_days(interview.start.date(), SEARCH_DAYS):
        start = datetime.combine(day, WORK_START)
        while start + duration <= datetime.combine(day, WORK_END):
            end = start + duration
            if (start > interview.start  # never earlier than planned: the candidate may not be ready
                    and within_preferences(start, end, pref)
                    and calendar.candidate_free(interview.application_id, start, end, ignore=interview.interview_id)
                    and all(calendar.assessor_free(s.assessor_id, start, end, ignore=interview.interview_id)
                            for s in interview.assessors)):
                return start, end
            start += SLOT_STEP
    return None


def _snapshot(interview: Interview, names: dict[str, str]) -> InterviewSnapshot:
    return InterviewSnapshot(start=interview.start, end=interview.end,
                             assessor_names=[names.get(s.assessor_id, s.assessor_id) for s in interview.assessors])
