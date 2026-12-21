"""Fake backend data, used until the backend endpoints exist. No real people: candidates are references only."""

HIRING_REQUESTS = [
    {"request_id": "REQ-2026-031", "job_title": "Développeur Python", "department": "IT",
     "status": "approved", "created_at": "2026-10-04", "skills": ["Python", "Django", "PostgreSQL"]},
    {"request_id": "REQ-2026-044", "job_title": "Data Analyst", "department": "Finance",
     "status": "approved", "created_at": "2026-11-12", "skills": ["SQL", "Power BI", "Excel"]},
    {"request_id": "REQ-2026-047", "job_title": "Développeur Full Stack", "department": "IT",
     "status": "rejected", "created_at": "2026-11-20", "skills": ["React", "Node.js", "Python"]},
    {"request_id": "REQ-2026-052", "job_title": "Chargé de communication", "department": "Marketing",
     "status": "submitted", "created_at": "2026-12-02", "skills": ["Rédaction", "Réseaux sociaux"]},
    {"request_id": "REQ-2026-055", "job_title": "Développeur Backend", "department": "IT",
     "status": "approved", "created_at": "2026-12-10", "skills": ["Java", "Spring", "PostgreSQL"]},
]

RECRUITMENTS = [
    {"recruitment_id": "REC-2025-018", "request_id": "REQ-2025-090", "job_title": "Développeur Python",
     "department": "IT", "status": "closed", "filled": True, "days_to_fill": 42},
    {"recruitment_id": "REC-2026-007", "request_id": "REQ-2026-012", "job_title": "Développeur Backend",
     "department": "IT", "status": "closed", "filled": False, "days_to_fill": None},
    {"recruitment_id": "REC-2026-021", "request_id": "REQ-2026-044", "job_title": "Data Analyst",
     "department": "Finance", "status": "open", "filled": False, "days_to_fill": None},
    {"recruitment_id": "REC-2026-024", "request_id": "REQ-2026-055", "job_title": "Développeur Backend",
     "department": "IT", "status": "open", "filled": False, "days_to_fill": None},
]

# CVs already in the system, reduced to the skills found in them.
CANDIDATE_POOL = [
    {"ref": "CAND-0101", "skills": ["Python", "Django", "PostgreSQL", "Docker"]},
    {"ref": "CAND-0102", "skills": ["Python", "FastAPI", "PostgreSQL"]},
    {"ref": "CAND-0103", "skills": ["Java", "Spring", "PostgreSQL"]},
    {"ref": "CAND-0104", "skills": ["Python", "Pandas", "SQL", "Power BI"]},
    {"ref": "CAND-0105", "skills": ["React", "Node.js", "TypeScript"]},
    {"ref": "CAND-0106", "skills": ["Python", "PostgreSQL", "Git"]},
    {"ref": "CAND-0107", "skills": ["SQL", "Excel", "Power BI"]},
    {"ref": "CAND-0108", "skills": ["Python", "Docker", "Kubernetes"]},
    {"ref": "CAND-0109", "skills": ["PHP", "Laravel", "MySQL"]},
    {"ref": "CAND-0110", "skills": ["Python", "Django", "React", "PostgreSQL"]},
]


# ---------------------------------------------------------------------------
# Interviews and assessors (action chatbot, scheduling)
# ---------------------------------------------------------------------------
# Designed so that "Mehdi withdraws next Tuesday afternoon" exercises every case:
#   INT-101 -> substitute (Amel), INT-105 -> new slot (Wednesday morning, candidate prefers mornings),
#   INT-102 -> substitute (Yacine), INT-103 -> not affected (morning), INT-108 -> other recruitment (hidden).

from datetime import date, datetime, time, timedelta  # noqa: E402

USERS = {
    "eval-1": {"name": "Nadia", "role": "internal_evaluator"},
    "rec-1": {"name": "Inès", "role": "recruiter"},
    "rec-2": {"name": "Karim", "role": "recruiter"},
    "asr-mehdi": {"name": "Mehdi", "role": "assessor"},
}

# Which recruitments each user works on (access comes from assignments, spec rule R8).
ASSIGNMENTS = {
    "eval-1": {"REC-2026-024"},
    "rec-1": {"REC-2026-024"},
    "rec-2": {"REC-2026-021"},
    "asr-mehdi": {"REC-2026-024", "REC-2026-021"},
}

ASSESSORS = [
    {"assessor_id": "asr-mehdi", "name": "Mehdi", "skills": ["Architecture", "Python"]},
    {"assessor_id": "asr-yacine", "name": "Yacine", "skills": ["Architecture", "Python"]},
    {"assessor_id": "asr-lotfi", "name": "Lotfi", "skills": ["PostgreSQL", "Bases de données"]},
    {"assessor_id": "asr-samia", "name": "Samia", "skills": ["Communication"]},
    {"assessor_id": "asr-amel", "name": "Amel", "skills": ["Architecture"]},
]

CANDIDATE_PREFERENCES = [
    {"application_id": "APP-205", "windows": [("09:00", "12:00")], "note": "préfère le matin"},
]


def next_monday(today: date | None = None) -> date:
    today = today or date.today()
    return today + timedelta(days=(7 - today.weekday()) or 7)


def _at(day: date, hour: int, minute: int = 0) -> str:
    return datetime.combine(day, time(hour, minute)).isoformat()


def build_interviews(monday: date) -> list[dict]:
    tue, wed = monday + timedelta(days=1), monday + timedelta(days=2)

    def itv(iid, rec, app, label, day, h, seats, confirmed=True, lang="fr"):
        return {"interview_id": iid, "recruitment_id": rec, "application_id": app, "candidate_label": label,
                "candidate_language": lang, "start": _at(day, h), "end": _at(day, h + 1), "type": "technique",
                "assessors": [{"assessor_id": a, "criteria": c} for a, c in seats],
                "status": "scheduled", "candidate_confirmed": confirmed, "version": 1}

    return [
        itv("INT-101", "REC-2026-024", "APP-201", "Candidat A", tue, 14,
            [("asr-mehdi", ["Architecture"]), ("asr-lotfi", ["PostgreSQL"])]),
        itv("INT-102", "REC-2026-024", "APP-202", "Candidat B", tue, 16, [("asr-mehdi", ["Architecture"])],
            lang="en"),
        itv("INT-103", "REC-2026-024", "APP-203", "Candidat C", tue, 10, [("asr-mehdi", ["Architecture"])]),
        itv("INT-104", "REC-2026-024", "APP-204", "Candidat D", tue, 14,
            [("asr-yacine", ["Architecture"]), ("asr-samia", ["Communication"])]),
        itv("INT-105", "REC-2026-024", "APP-205", "Candidat E", tue, 15, [("asr-mehdi", ["Architecture"])],
            confirmed=False),
        itv("INT-106", "REC-2026-021", "APP-206", "Candidat F", tue, 15, [("asr-yacine", ["Architecture"])]),
        itv("INT-107", "REC-2026-024", "APP-207", "Candidat G", wed, 9, [("asr-mehdi", ["Architecture"])]),
        itv("INT-108", "REC-2026-021", "APP-208", "Candidat H", tue, 13, [("asr-mehdi", ["Python"])]),
    ]


def build_unavailability(monday: date) -> list[dict]:
    tue = monday + timedelta(days=1)
    return [{"assessor_id": "asr-amel", "start": _at(tue, 15), "end": _at(tue, 17), "reason": "formation"}]
