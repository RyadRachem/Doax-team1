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
