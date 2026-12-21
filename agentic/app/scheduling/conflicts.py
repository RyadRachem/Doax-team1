"""Double-booking checks, run on the final state before anything is saved."""

from itertools import combinations

from app.scheduling.availability import overlaps
from app.schemas.scheduling import ACTIVE_INTERVIEW_STATUSES, Interview


def find_conflicts(interviews: list[Interview]) -> list[str]:
    active = [i for i in interviews if i.status in ACTIVE_INTERVIEW_STATUSES]
    problems = []
    for a, b in combinations(active, 2):
        if not overlaps(a.start, a.end, b.start, b.end):
            continue
        shared = {s.assessor_id for s in a.assessors} & {s.assessor_id for s in b.assessors}
        for assessor_id in sorted(shared):
            problems.append(f"{assessor_id} est réservé deux fois ({a.interview_id} et {b.interview_id}).")
        if a.application_id == b.application_id:
            problems.append(f"Le candidat {a.candidate_label} a deux entretiens en même temps "
                            f"({a.interview_id} et {b.interview_id}).")
    return problems
