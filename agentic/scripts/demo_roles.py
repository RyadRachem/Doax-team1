"""Read-only F8 demo. Every response is fictional and served in-process."""
from types import SimpleNamespace

import httpx

from app.roles.backend import RoleBackend
from app.roles.comparison import compare_roles


def example(number=1, **changes):
    row = {
        "id": f"req_{number}", "manager": {"id": "usr_demo", "full_name": "Demo Manager"},
        "title": "Backend Developer", "reason": "new_position", "reason_details": None,
        "start_date": "2027-03-01", "responsibilities": "Build Python APIs and maintain payment services",
        "positions": [{"location": "Alger", "count": 1}], "languages": [], "tools": [],
        "skills": [{"name": "Python", "category": "must", "level": None, "years": 2},
                   {"name": "SQL", "category": "nice", "level": None, "years": None}],
        "status": "closed", "stage": 9, "version": 6, "rejection_code": None,
        "rejection_text": None, "created_at": "2026-04-03T10:00:00Z", "updated_at": "2026-08-10T08:00:00Z",
    }
    return {**row, **changes}


def respond(request):
    if request.url.path == "/auth/me":
        return httpx.Response(200, json={"id": "usr_demo", "role": "manager", "must_change_password": False})
    if request.url.path == "/requests":
        items = [example(), example(2, title="Frontend Developer", status="submitted", stage=2)]
        return httpx.Response(200, json={"items": items, "total": 2, "page": 1, "page_size": 100})
    return httpx.Response(404)


def main():
    draft = {
        "job_title": "Backend Developer", "location": "Oran", "headcount": 2,
        "responsibilities": ["Build Python APIs", "Maintain payment services"],
        "skills": [{"name": name, "category": "must_have"} for name in ["Python", "SQL", "Docker"]],
    }
    backend = RoleBackend(transport=httpx.MockTransport(respond))
    user = SimpleNamespace(user_id="usr_demo", token="offline-sample")
    report = compare_roles(draft, user, backend)
    print("Fictional manager history. No requests were created or submitted.")
    print(report.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
