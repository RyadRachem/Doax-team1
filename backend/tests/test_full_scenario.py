"""One end-to-end scenario through the whole backend, as the six actors would live it.

HR bootstraps the team -> every new user changes the temporary password -> the manager writes
a request (incomplete submit, return loop, approval) -> HR assigns a recruiter and an internal
evaluator -> the manager builds the grid -> the recruiter's posting and strategy go through HR
review (stages 3 -> 4 -> 5) -> candidates apply (with an imported CV profile) -> the internal
evaluator sets up skills and plans interviews (suggestions, slots, conflicts, invitation,
candidate confirmation) -> an assessor withdraws and the interview is rescheduled -> assessors
prepare, read the CV, autosave, submit -> the interview is evaluated -> audit trail -> logout.

Candidates, applications and CV documents have no API yet: they are written to the database,
as the import contract in docs/ expects them to exist. Everything else goes through HTTP.
"""

import hashlib
import json
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select

from app.core.database import new_session
from app.models import (
    Application,
    AuditLog,
    Candidate,
    CandidateDocument,
    EmailLog,
    JobPosting,
    RecruitmentRequest,
    Role,
    StatusHistory,
)
from app.services.cv_profile import build_profile
from app.services.scheduling import WORKING_DAYS
from tests.helpers import GRID, POSTING_COMPLETE, full_request
from tests.stage7 import at, move_to_past, next_workday, token_from

CV_EXAMPLE = Path(__file__).resolve().parents[2] / "docs" / "request.example.json"


def ok(r, code=200):
    assert r.status_code == code, f"{r.request.method} {r.request.url} -> {r.status_code} {r.text}"
    return r.json() if r.content else None


def refused(r, code, error=None):
    assert r.status_code == code, f"{r.request.method} {r.request.url} -> {r.status_code} {r.text}"
    if error:
        assert r.json()["code"] == error, r.json()


def test_whole_recruitment_journey(client, make_user, auth, mail, db):
    # ------------------------------------------------------------------ 0. platform is up
    assert ok(client.get("/health"))
    refused(client.get("/auth/me"), 401)
    hr = auth(make_user(Role.HR))  # the first HR account comes from the seed

    # ------------------------------------------------------------------ 1. HR builds the team
    people = {
        "manager": ("Karim Manager", "manager"),
        "recruiter": ("Rania Recruteur", "recruiter"),
        "evaluator": ("Ines Evaluatrice", "internal_evaluator"),
        "amel": ("Amel", "assessor"),
        "brahim": ("Brahim", "assessor"),
        "chafia": ("Chafia", "assessor"),
    }
    ids, h = {}, {"hr": hr}
    for key, (name, role) in people.items():
        created = ok(
            client.post(
                "/users",
                json={"full_name": name, "email": f"{key}@doxa.test", "role": role},
                headers=hr,
            ),
            201,
        )
        assert created["must_change_password"] is True
        ids[key] = created["id"]
        tokens = ok(
            client.post(
                "/auth/login",
                json={"email": f"{key}@doxa.test", "password": created["temporary_password"]},
            )
        )
        pending = {"Authorization": f"Bearer {tokens['access_token']}"}
        refused(client.get("/assignments", headers=pending), 403, "password_change_required")
        fresh = ok(
            client.post(
                "/auth/change-password",
                json={
                    "current_password": created["temporary_password"],
                    "new_password": f"{key}-new-password-2027",
                },
                headers=pending,
            )
        )
        h[key] = {"Authorization": f"Bearer {fresh['access_token']}"}
        assert ok(client.get("/auth/me", headers=h[key]))["role"] == role
    refused(
        client.post(
            "/users",
            json={"full_name": "x", "email": "manager@doxa.test", "role": "manager"},
            headers=hr,
        ),
        409,
    )
    refused(client.get("/users", headers=h["manager"]), 403)
    assert ok(client.get("/users?role=assessor", headers=hr))["total"] == 3

    # ------------------------------------------------------------------ 2. manager's request
    mail.outbox.clear()
    draft = ok(client.post("/requests", json={"title": "Data analyst"}, headers=h["manager"]), 201)
    assert draft["status"] == "draft" and draft["stage"] == 1
    r = client.post(
        f"/requests/{draft['id']}/submit", json={"version": draft["version"]}, headers=h["manager"]
    )
    refused(r, 422)
    assert [m["to"] for m in mail.outbox] == ["manager@doxa.test"]  # missing-items e-mail

    rid = draft["id"]
    req = ok(
        client.patch(
            f"/requests/{rid}",
            json={"version": draft["version"], **full_request()},
            headers=h["manager"],
        )
    )
    req = ok(
        client.post(
            f"/requests/{rid}/submit", json={"version": req["version"]}, headers=h["manager"]
        )
    )
    assert (req["status"], req["stage"]) == ("submitted", 2)
    track = ok(client.get(f"/requests/{rid}/tracking", headers=h["manager"]))
    assert track["waiting_on"] == "hr"
    ok(
        client.post(
            f"/requests/{rid}/comments", json={"body": "Urgent pour mars"}, headers=h["manager"]
        ),
        201,
    )

    # HR sends it back, manager corrects, HR approves
    refused(
        client.post(
            f"/requests/{rid}/review/approve",
            json={"version": req["version"]},
            headers=h["manager"],
        ),
        403,
    )
    req = ok(
        client.post(
            f"/requests/{rid}/review/return",
            json={"version": req["version"], "comment": "Préciser les outils"},
            headers=hr,
        )
    )
    assert (req["status"], req["stage"]) == ("returned", 1)
    req = ok(
        client.patch(
            f"/requests/{rid}",
            json={"version": req["version"], "tools": ["Power BI", "dbt"]},
            headers=h["manager"],
        )
    )
    req = ok(
        client.post(
            f"/requests/{rid}/submit", json={"version": req["version"]}, headers=h["manager"]
        )
    )
    assert [v["version_no"] for v in ok(client.get(f"/requests/{rid}/versions", headers=hr))] == [
        1,
        2,
    ]
    req = ok(
        client.post(f"/requests/{rid}/review/approve", json={"version": req["version"]}, headers=hr)
    )
    assert (req["status"], req["stage"]) == ("approved", 3)
    comments = ok(client.get(f"/requests/{rid}/comments", headers=hr))
    assert [c["author_role"] for c in comments] == ["manager", "hr"]

    # ------------------------------------------------------------------ 3. assignments
    refused(client.get(f"/requests/{rid}", headers=h["recruiter"]), 404)  # not assigned yet
    refused(client.get("/requests", headers=h["amel"]), 403)
    for key, role in (("recruiter", "recruiter"), ("evaluator", "internal_evaluator")):
        ok(
            client.post(
                "/assignments",
                json={"user_id": ids[key], "request_id": rid, "role_in_request": role},
                headers=hr,
            ),
            201,
        )
    assert ok(client.get(f"/requests/{rid}", headers=h["recruiter"]))["id"] == rid
    assert ok(client.get("/assignments", headers=h["evaluator"]))["total"] == 1
    assert ok(client.get("/requests", headers=h["evaluator"]))["total"] == 1

    # ------------------------------------------------------------------ 4. evaluation grid
    grid = ok(client.put(f"/requests/{rid}/grid", json=GRID, headers=h["manager"]))
    assert grid["version_no"] == 1 and len(grid["criteria"]) == 2
    refused(client.put(f"/requests/{rid}/grid", json=GRID, headers=h["recruiter"]), 403)
    assert ok(client.get(f"/requests/{rid}/grid", headers=h["evaluator"]))["id"] == grid["id"]

    # ------------------------------------------------------------------ 5. posting (stage 3 -> 4)
    rh = h["recruiter"]
    refused(client.post(f"/requests/{rid}/strategy", headers=rh), 409)  # strategy waits stage 4
    post = ok(client.post(f"/requests/{rid}/posting", headers=rh), 201)
    assert post["title"] == "Data analyst" and post["work_location"] == "Alger, Oran"
    refused(
        client.post(
            f"/requests/{rid}/posting/submit", json={"version": post["version"]}, headers=rh
        ),
        422,
    )  # employment terms missing
    post = ok(
        client.patch(
            f"/requests/{rid}/posting",
            json={"version": post["version"], **POSTING_COMPLETE},
            headers=rh,
        )
    )
    post = ok(
        client.post(
            f"/requests/{rid}/posting/submit", json={"version": post["version"]}, headers=rh
        )
    )
    post = ok(
        client.post(
            f"/requests/{rid}/posting/return",
            json={"version": post["version"], "comment": "Préciser le salaire"},
            headers=hr,
        )
    )
    post = ok(
        client.patch(
            f"/requests/{rid}/posting",
            json={"version": post["version"], "employment_terms": "CDI 120k DA"},
            headers=rh,
        )
    )
    post = ok(
        client.post(
            f"/requests/{rid}/posting/submit", json={"version": post["version"]}, headers=rh
        )
    )
    post = ok(
        client.post(
            f"/requests/{rid}/posting/approve", json={"version": post["version"]}, headers=hr
        )
    )
    assert post["status"] == "approved"
    assert ok(client.get(f"/requests/{rid}", headers=h["manager"]))["stage"] == 4

    # ------------------------------------------------------------------ 6. strategy (4 -> 5)
    strat = ok(client.post(f"/requests/{rid}/strategy", headers=rh), 201)
    strat = ok(
        client.patch(
            f"/requests/{rid}/strategy",
            json={
                "version": strat["version"],
                "channels": [
                    {"name": "LinkedIn", "justification": "Profils data"},
                    {"name": "Université", "justification": "Jeunes diplômés"},
                ],
            },
            headers=rh,
        )
    )
    strat = ok(
        client.post(
            f"/requests/{rid}/strategy/submit", json={"version": strat["version"]}, headers=rh
        )
    )
    strat = ok(
        client.post(
            f"/requests/{rid}/strategy/approve", json={"version": strat["version"]}, headers=hr
        )
    )
    for i in (0, 1):
        strat = ok(
            client.post(
                f"/requests/{rid}/strategy/channels/{i}/done",
                json={"version": strat["version"]},
                headers=rh,
            )
        )
    assert all(c["done_at"] for c in strat["channels"])
    track = ok(client.get(f"/requests/{rid}/tracking", headers=h["manager"]))
    assert track["stage"] == 5
    stages = db.scalars(
        select(StatusHistory)
        .where(StatusHistory.entity_type == "request_stage")
        .order_by(StatusHistory.id)
    ).all()
    assert [(s.from_status, s.to_status) for s in stages] == [("3", "4"), ("4", "5")]

    # ------------------------------------------------------------------ 7. candidates apply
    s = new_session()
    try:
        posting = s.scalar(
            select(JobPosting).join(RecruitmentRequest).where(RecruitmentRequest.public_id == rid)
        )
        apps = []
        for i, name in enumerate(["Yasmine Benali", "Omar Kaci", "Lina Haddad"], start=1):
            c = Candidate(full_name=name, email=f"candidat{i}@example.org")
            s.add(c)
            s.flush()
            a = Application(candidate_id=c.id, posting_id=posting.id, status="shortlisted")
            s.add(a)
            s.flush()
            apps.append(a)
        # Yasmine's CV, imported with the profile of docs/request.example.json
        pdf = b"%PDF-1.7 fake cv of Yasmine"
        sha = hashlib.sha256(pdf).hexdigest()
        doc = CandidateDocument(
            application_id=apps[0].id,
            sha256=sha,
            original_filename="cv_yasmine.pdf",
            content_type="application/pdf",
            size_bytes=len(pdf),
        )
        s.add(doc)
        s.flush()
        payload = json.loads(CV_EXAMPLE.read_text("utf-8"))
        payload["document_sha256"] = sha
        s.add(build_profile(payload, apps[0].id, doc))
        s.commit()
        app_ids = [a.public_id for a in apps]
    finally:
        s.close()

    # ------------------------------------------------------------------ 8. evaluator setup
    eh = h["evaluator"]
    refused(client.get("/evaluation/dashboard", headers=h["amel"]), 403, "wrong_role")
    dash = ok(client.get("/evaluation/dashboard", headers=eh))
    assert [a["candidate"]["full_name"] for a in dash["to_schedule"]] == [
        "Yasmine Benali",
        "Omar Kaci",
        "Lina Haddad",
    ]
    sk = {
        k: ok(client.post("/evaluation/skills", json={"label": label}, headers=eh), 201)["id"]
        for k, label in {"sql": "SQL avancé", "bi": "Power BI", "com": "Communication"}.items()
    }
    refused(client.post("/evaluation/skills", json={"label": "x"}, headers=h["amel"]), 403)
    levels = {"amel": {"sql": 5, "com": 3}, "brahim": {"bi": 4}, "chafia": {"bi": 5, "sql": 3}}
    for who, lv in levels.items():
        ok(
            client.put(
                f"/evaluation/assessors/{ids[who]}/skills",
                json={"skills": [{"skill_id": sk[k], "level": n} for k, n in lv.items()]},
                headers=eh,
            )
        )

    day = next_workday(2)
    day2 = day + timedelta(days=1)
    while day2.weekday() not in WORKING_DAYS:
        day2 += timedelta(days=1)
    for who in ("amel", "brahim", "chafia"):
        for d in (day, day2):
            ok(
                client.post(
                    "/assessor/availabilities",
                    json={
                        "starts_at": at(d, 8).isoformat(),
                        "ends_at": at(d, 17).isoformat(),
                    },
                    headers=h[who],
                ),
                201,
            )
    directory = ok(client.get("/evaluation/assessors", headers=eh))
    assert {a["full_name"] for a in directory["items"]} >= {"Amel", "Brahim", "Chafia"}

    sugg = ok(
        client.post(
            "/evaluation/suggestions",
            json={
                "skill_id": sk["sql"],
                "starts_at": at(day, 10).isoformat(),
                "duration_minutes": 60,
            },
            headers=eh,
        )
    )
    assert [x["full_name"] for x in sugg["suggestions"]] == ["Amel", "Chafia"]
    slots = ok(
        client.post(
            "/evaluation/slots",
            json={
                "assessor_ids": [ids["amel"], ids["brahim"]],
                "duration_minutes": 60,
                "application_id": app_ids[0],
                "limit": 2,
                "from_time": at(day, 0).isoformat(),
            },
            headers=eh,
        )
    )
    assert slots[0]["starts_at"] == at(day, 8, 30).isoformat()

    # ------------------------------------------------------------------ 9. planning
    def body(start, pairs):
        return {
            "type": "technical",
            "duration_minutes": 60,
            "location": "Salle Atlas, Alger",
            "starts_at": start.isoformat(),
            "assignments": [{"skill_id": sk[s], "assessor_id": ids[a]} for s, a in pairs],
        }

    mail.outbox.clear()
    iv1 = ok(
        client.post(
            f"/evaluation/applications/{app_ids[0]}/interviews",
            json=body(at(day, 10), [("sql", "amel"), ("bi", "chafia")]),
            headers=eh,
        ),
        201,
    )
    iv2 = ok(
        client.post(
            f"/evaluation/applications/{app_ids[1]}/interviews",
            json=body(at(day, 14), [("bi", "brahim")]),
            headers=eh,
        ),
        201,
    )
    assert iv1["status"] == "invited" and iv1["evaluations_expected"] == 2
    assert [m["to"] for m in mail.outbox] == ["candidat1@example.org", "candidat2@example.org"]
    # Amel cannot be in two places; Brahim has no SQL skill
    check = ok(
        client.post(
            f"/evaluation/applications/{app_ids[2]}/interviews/check",
            json=body(at(day, 10, 30), [("sql", "amel")]),
            headers=eh,
        )
    )
    assert [c["code"] for c in check["conflicts"]] == ["assessor_double_booked"]
    refused(
        client.post(
            f"/evaluation/applications/{app_ids[2]}/interviews",
            json=body(at(day, 11), [("sql", "brahim")]),
            headers=eh,
        ),
        409,
        "assessor_without_skill",
    )
    # Yasmine confirms from her e-mail
    token = token_from(mail.outbox[0]["body"])
    assert ok(client.post(f"/public/candidate/{token}/confirm-interview"))["status"] == "confirmed"

    # ------------------------------------------------------------------ 10. withdraw + replan
    mail.outbox.clear()
    refused(
        client.post(
            f"/assessor/interviews/{iv2['id']}/withdraw", json={"reason": "x"}, headers=h["amel"]
        ),
        404,
    )
    assert (
        ok(
            client.post(
                f"/assessor/interviews/{iv2['id']}/withdraw",
                json={"reason": "Formation imprévue"},
                headers=h["brahim"],
            )
        )["status"]
        == "to_reschedule"
    )
    [queued] = ok(client.get("/evaluation/replanning", headers=eh))
    assert queued["interview"]["id"] == iv2["id"]
    assert [s["full_name"] for s in queued["vacancies"][0]["suggestions"]] == ["Chafia"]
    version = ok(client.get(f"/evaluation/interviews/{iv2['id']}", headers=eh))["version"]
    applied = ok(
        client.post(
            "/evaluation/replanning/apply",
            json={
                "changes": [
                    {
                        "interview_id": iv2["id"],
                        "version": version,
                        "option": "reschedule",
                        "starts_at": at(day2, 9).isoformat(),
                        "assignments": [{"skill_id": sk["bi"], "assessor_id": ids["chafia"]}],
                    }
                ]
            },
            headers=eh,
        )
    )
    assert applied["items"][0]["candidate_notified"] is True
    assert [m["to"] for m in mail.outbox] == ["candidat2@example.org"]
    assert ok(client.get("/evaluation/replanning", headers=eh)) == []

    # ------------------------------------------------------------------ 11. assessors evaluate
    mine = ok(client.get("/assessor/interviews", headers=h["amel"]))
    assert [i["id"] for i in mine["items"]] == [iv1["id"]]
    prep = ok(client.get(f"/assessor/interviews/{iv1['id']}", headers=h["amel"]))
    assert prep["cv_available"] is True and prep["offer"]["title"] == "Data analyst"
    assert [s["label"] for s in prep["interview"]["my_skills"]] == ["SQL avancé"]
    cv = ok(client.get(f"/assessor/interviews/{iv1['id']}/cv", headers=h["amel"]))
    assert cv["original_filename"] == "cv_yasmine.pdf" and "contact" not in cv["profile"]
    refused(client.get(f"/assessor/interviews/{iv1['id']}", headers=h["brahim"]), 404)

    url = f"/assessor/interviews/{iv1['id']}/evaluation"
    ev = ok(
        client.put(
            url,
            json={"version": 0, "scores": [{"skill_id": sk["sql"], "score": 4}]},
            headers=h["amel"],
        )
    )
    assert ev["status"] == "draft"
    refused(
        client.post(f"{url}/submit", json={"version": ev["version"]}, headers=h["amel"]),
        409,
        "interview_not_started",
    )
    move_to_past(iv1["id"])  # the interview took place
    refused(client.post(f"{url}/submit", json={"version": ev["version"]}, headers=h["amel"]), 422)
    ev = ok(
        client.put(
            url,
            json={
                "version": ev["version"],
                "recommendation": "favorable",
                "general_assessment": "Très solide en SQL",
                "scores": [{"skill_id": sk["sql"], "observation": "Requêtes fenêtrées maîtrisées"}],
            },
            headers=h["amel"],
        )
    )
    ev = ok(client.post(f"{url}/submit", json={"version": ev["version"]}, headers=h["amel"]))
    assert ev["status"] == "submitted" and ev["read_only"] is True and ev["score"] == "4.00"
    refused(
        client.get(f"/assessor/interviews/{iv1['id']}/cv", headers=h["amel"]),
        403,
        "cv_access_ended",
    )

    status = ok(client.get(f"/evaluation/interviews/{iv1['id']}", headers=eh))
    assert status["status"] == "held"
    pending = ok(client.get("/evaluation/dashboard", headers=eh))["pending_evaluations"]
    assert [m["full_name"] for m in pending[0]["missing_assessors"]] == ["Chafia"]
    mail.outbox.clear()
    ok(client.post(f"/evaluation/interviews/{iv1['id']}/remind", headers=eh))
    assert [m["to"] for m in mail.outbox] == ["chafia@doxa.test"]

    ev = ok(
        client.put(
            url,
            json={
                "version": 0,
                "recommendation": "reserved",
                "scores": [{"skill_id": sk["bi"], "score": 3, "observation": "Bases correctes"}],
            },
            headers=h["chafia"],
        )
    )
    ok(client.post(f"{url}/submit", json={"version": ev["version"]}, headers=h["chafia"]))
    assert ok(client.get(f"/evaluation/interviews/{iv1['id']}", headers=eh))["status"] == (
        "evaluated"
    )
    db.expire_all()
    statuses = dict(db.execute(select(Application.public_id, Application.status)).all())
    assert statuses == {
        app_ids[0]: "evaluated",
        app_ids[1]: "shortlisted",
        app_ids[2]: "shortlisted",
    }

    # ------------------------------------------------------------------ 12. traces
    actions = set(db.scalars(select(AuditLog.action)).all())
    for expected in (
        "user_created",
        "interview_planned",
        "interview_assessor_withdrew",
        "interview_replanned",
        "evaluation_submitted",
    ):
        assert expected in actions, (expected, sorted(actions))
    purposes = set(db.scalars(select(EmailLog.purpose)).all())
    assert "interview_invitation" in purposes

    # ------------------------------------------------------------------ 13. logout
    tokens = ok(
        client.post(
            "/auth/login",
            json={"email": "manager@doxa.test", "password": "manager-new-password-2027"},
        )
    )
    mh = {"Authorization": f"Bearer {tokens['access_token']}"}
    assert (
        client.post(
            "/auth/logout", json={"refresh_token": tokens["refresh_token"]}, headers=mh
        ).status_code
        == 204
    )
    refused(client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]}), 401)
