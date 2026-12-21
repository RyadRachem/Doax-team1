"""Place shortlisted candidates into interview slots. Plain code: the same data always gives the same schedule.

For each candidate, in shortlist order, the earliest slot where:
  - the slot is in working hours and in the candidate's preferred hours,
  - the candidate has no other interview at that time,
  - every criterion has a qualified assessor who is free and under the daily limit
    (least busy first; one assessor may cover several criteria).
Each placed interview is added to the working calendar, so the next candidate sees it.
"""

from datetime import date, datetime, time, timedelta

from app.scheduling.availability import SLOT_STEP, WORK_END, WORK_START, Calendar, within_preferences
from app.schemas.scheduling import AssessorSeat, CandidatePreference, Interview, ShortlistedCandidate


def _panel(criteria: list[str], qualified: dict[str, list[str]], calendar: Calendar, start: datetime,
           end: datetime, max_per_day: int) -> list[AssessorSeat] | None:
    chosen: dict[str, list[str]] = {}
    for criterion in criteria:
        options = [a for a in qualified.get(criterion, [])
                   if calendar.assessor_free(a, start, end) and calendar.day_load(a, start.date()) < max_per_day]
        if not options:
            return None
        already_in_panel = [a for a in options if a in chosen]
        pick = already_in_panel[0] if already_in_panel else min(options, key=lambda a: (calendar.workload(a), a))
        chosen.setdefault(pick, []).append(criterion)
    return [AssessorSeat(assessor_id=a, criteria=c) for a, c in chosen.items()]


# Why a candidate has no slot. OUTSIDE_HOURS cannot be solved by searching more days.
OUTSIDE_HOURS, NO_DAYS, NO_SLOT = "outside_hours", "no_days", "no_slot"


def why_not(pref: CandidatePreference | None, days: list[date]) -> tuple[str, str]:
    """(code, explanation in French)."""
    if pref and pref.windows and not any(
            time.fromisoformat(b) < WORK_END and time.fromisoformat(f) > WORK_START for b, f in pref.windows):
        hours = ", ".join(f"{b}–{f}" for b, f in pref.windows)
        return OUTSIDE_HOURS, f"ses disponibilités ({hours}) sont hors des horaires de travail"
    if not days:
        return NO_DAYS, "aucun jour ouvré disponible dans la période"
    return NO_SLOT, "aucun créneau où les évaluateurs qualifiés sont libres"


def schedule_candidates(
    candidates: list[ShortlistedCandidate],
    criteria: list[str],
    duration: timedelta,
    qualified: dict[str, list[str]],
    calendar: Calendar,
    preferences: dict[str, CandidatePreference],
    days: list[date],
    recruitment_id: str,
    max_per_day: int,
    interview_type: str = "technique",
) -> tuple[list[Interview], list[tuple[ShortlistedCandidate, str, str]]]:
    """Returns (placed interviews, [(candidate, code, reason)] for those without a slot). Changes `calendar`."""
    placed: list[Interview] = []
    unplaced: list[tuple[ShortlistedCandidate, str, str]] = []
    for candidate in candidates:
        pref = preferences.get(candidate.application_id)
        found = None
        for day in days:
            start = datetime.combine(day, WORK_START)
            while start + duration <= datetime.combine(day, WORK_END) and found is None:
                end = start + duration
                if within_preferences(start, end, pref) and calendar.candidate_free(candidate.application_id,
                                                                                     start, end):
                    seats = _panel(criteria, qualified, calendar, start, end, max_per_day)
                    if seats:
                        found = Interview(
                            interview_id=f"PLAN-{candidate.application_id}", recruitment_id=recruitment_id,
                            application_id=candidate.application_id, candidate_label=candidate.candidate_label,
                            candidate_language=candidate.language, start=start, end=end, type=interview_type,
                            assessors=seats, status="proposed", candidate_confirmed=False)
                start += SLOT_STEP
            if found:
                break
        if found:
            calendar.add(found)
            placed.append(found)
        else:
            unplaced.append((candidate, *why_not(pref, days)))
    return placed, unplaced
