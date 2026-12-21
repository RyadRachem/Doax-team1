"""Check a proposed schedule against the rules. Whoever made it (the orchestrator LLM or plain code), it is only
shown for approval, and only executed after approval, if this returns no problem.

Used twice: before the card (errors go back to the orchestrator, which must fix them), and at confirm time with
fresh data (any problem = the proposal is stale).
"""

from datetime import date, timedelta

from app.manager.draft import normalize
from app.scheduling.availability import WORKING_WEEKDAYS, Calendar, within_preferences
from app.schemas.scheduling import (
    ACTIVE_INTERVIEW_STATUSES,
    Assessor,
    CandidatePreference,
    Interview,
    ShortlistedCandidate,
    Unavailability,
)


def validate_schedule(
    placed: list[Interview],
    to_contact: list[str],
    candidates: list[ShortlistedCandidate],
    criteria: list[str],
    duration_minutes: int,
    max_per_day: int,
    assessors: list[Assessor],
    existing: list[Interview],
    unavailability: list[Unavailability],
    closed_days: set[date],
    preferences: dict[str, CandidatePreference],
    today: date,
) -> list[str]:
    """Returns the problems, in French. Empty list = valid."""
    problems: list[str] = []
    labels = {c.application_id: c.candidate_label for c in candidates}
    skills = {a.assessor_id: {normalize(s) for s in a.skills} for a in assessors}
    names = {a.assessor_id: a.name for a in assessors}

    # every candidate exactly once: placed or to contact
    handled = [i.application_id for i in placed] + list(to_contact)
    for app_id in labels:
        count = handled.count(app_id)
        if count == 0:
            problems.append(f"{labels[app_id]} n'est ni planifié ni marqué « à contacter ».")
        elif count > 1:
            problems.append(f"{labels[app_id]} apparaît plusieurs fois.")
    for app_id in set(handled) - set(labels):
        problems.append(f"{app_id} ne fait pas partie des candidats à planifier.")

    # nobody scheduled them in the meantime
    for i in placed:
        if any(e.application_id == i.application_id and e.recruitment_id == i.recruitment_id
               and e.status in ACTIVE_INTERVIEW_STATUSES for e in existing):
            problems.append(f"{i.candidate_label} a déjà un entretien pour ce recrutement.")

    calendar = Calendar(existing, unavailability)
    for i in sorted(placed, key=lambda x: x.start):
        who = labels.get(i.application_id, i.application_id)
        day = i.start.date()
        if i.end - i.start != timedelta(minutes=duration_minutes):
            problems.append(f"{who} : durée différente de {duration_minutes} min.")
        if day <= today or day.weekday() not in WORKING_WEEKDAYS or day in closed_days:
            problems.append(f"{who} : le {day:%d/%m} n'est pas un jour possible.")
        if not within_preferences(i.start, i.end, preferences.get(i.application_id)):
            problems.append(f"{who} : créneau hors de ses préférences horaires.")
        if not calendar.candidate_free(i.application_id, i.start, i.end):
            problems.append(f"{who} : a déjà un entretien à ce moment.")

        covered = {normalize(c) for seat in i.assessors for c in seat.criteria}
        for criterion in criteria:
            if normalize(criterion) not in covered:
                problems.append(f"{who} : personne n'évalue « {criterion} ».")
        for seat in i.assessors:
            name = names.get(seat.assessor_id, seat.assessor_id)
            for c in seat.criteria:
                if normalize(c) not in skills.get(seat.assessor_id, set()):
                    problems.append(f"{who} : {name} n'est pas qualifié pour « {c} ».")
            if not calendar.assessor_free(seat.assessor_id, i.start, i.end):
                problems.append(f"{who} : {name} n'est pas libre le {i.start:%d/%m à %H:%M}.")
            elif calendar.day_load(seat.assessor_id, day) >= max_per_day:
                problems.append(f"{who} : {name} dépasse {max_per_day} entretiens le {day:%d/%m}.")
        calendar.add(i)
    return problems
