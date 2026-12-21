"""Internal evaluator: planning, suggestions, slots, conflicts (409), permissions (403),
invitation e-mail and candidate confirmation."""

from datetime import timedelta

from sqlalchemy import select

from app.models import AuditLog, EmailLog, Interview, InterviewAssignment
from tests.stage7 import at, plan, planned, token_from, w  # noqa: F401


def test_plan_interview_queues_invitation(client, w, mail, db):  # noqa: F811
    start = at(w.day, 10)
    iv = planned(client, w, 0, start, [("archi", "amel"), ("bdd", "chafia")])
    assert iv["status"] == "invited"  # direct planning: the candidate is invited at once
    assert iv["candidate"]["full_name"] == "Candidat 1"
    assert {(a["skill_label"], a["assessor_name"]) for a in iv["assessors"]} == {
        ("Architecture logicielle", "Amel"),
        ("Bases de données", "Chafia"),
    }
    assert (iv["evaluations_submitted"], iv["evaluations_expected"]) == (0, 2)

    assert len(mail.outbox) == 1
    msg = mail.outbox[0]
    assert msg["to"] == "candidat1@example.org"
    assert "invitation" in msg["subject"]
    for text in (
        "Entretien technique",
        "10:00",
        "11:00",
        "Salle Atlas",
        "Amel",
        "Chafia",
        "À préparer",
        "/entretien/confirmer/",
    ):
        assert text in msg["body"]
    log = db.scalars(select(EmailLog).where(EmailLog.purpose == "interview_invitation")).all()
    assert [(e.object_ref, e.status) for e in log] == [(iv["id"], "sent")]
    assert db.scalar(select(AuditLog).where(AuditLog.action == "interview_planned"))


def test_candidate_confirms_with_the_token(client, w, mail):  # noqa: F811
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    token = token_from(mail.outbox[0]["body"])
    r = client.post(f"/public/candidate/{token}/confirm-interview")
    assert r.status_code == 200 and r.json()["status"] == "confirmed"
    again = client.post(f"/public/candidate/{token}/confirm-interview")
    assert again.status_code == 200  # idempotent
    got = client.get(f"/evaluation/interviews/{iv['id']}", headers=w.h["ie"]).json()
    assert got["status"] == "confirmed" and got["confirmed_at"]
    assert client.post("/public/candidate/" + "x" * 40 + "/confirm-interview").status_code == 404


def test_suggestions_are_ranked_with_reasons(client, w):  # noqa: F811
    planned(client, w, 1, at(w.day, 8, 30), [("archi", "djamel")])  # djamel now has 1 this week
    r = client.post(
        "/evaluation/suggestions",
        json={
            "skill_id": w.sid("archi"),
            "starts_at": at(w.day, 10).isoformat(),
            "duration_minutes": 60,
        },
        headers=w.h["ie"],
    )
    assert r.status_code == 200, r.text
    body = r.json()
    # level desc (Amel 5), then workload (Brahim 0 before Djamel 1, both level 3)
    assert [s["full_name"] for s in body["suggestions"]] == ["Amel", "Brahim", "Djamel"]
    assert body["suggestions"][0]["reasons"][0] == "Niveau 5/5 en « Architecture logicielle »"
    assert body["suggestions"][2]["interviews_this_week"] == 1
    assert [s["full_name"] for s in body["excluded"]] == ["Chafia"]
    assert "Ne possède pas" in body["excluded"][0]["reasons"][0]


def test_busy_assessor_is_not_suggested_for_an_overlapping_slot(client, w):  # noqa: F811
    planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    body = client.post(
        "/evaluation/suggestions",
        json={
            "skill_id": w.sid("archi"),
            "starts_at": at(w.day, 10, 30).isoformat(),
            "duration_minutes": 60,
        },
        headers=w.h["ie"],
    ).json()
    assert "Amel" not in [s["full_name"] for s in body["suggestions"]]
    amel = next(s for s in body["excluded"] if s["full_name"] == "Amel")
    assert any("Déjà en entretien de 10:00 à 11:00" in r for r in amel["reasons"])


def test_compatible_slots(client, w):  # noqa: F811
    planned(client, w, 0, at(w.day, 8, 30), [("archi", "amel")])  # Amel busy 08:30-09:30
    r = client.post(
        "/evaluation/slots",
        json={
            "assessor_ids": [w.uid("amel"), w.uid("chafia")],
            "duration_minutes": 60,
            "application_id": w.apps[1].public_id,
            "limit": 3,
            "from_time": at(w.day, 0).isoformat(),
        },
        headers=w.h["ie"],
    )
    assert r.status_code == 200, r.text
    starts = [s["starts_at"] for s in r.json()]
    assert starts == [at(w.day, h, m).isoformat() for h, m in ((9, 30), (10, 0), (10, 30))]


def _conflict(client, w, app_idx, start, pairs, code, minutes=60):  # noqa: F811
    r = plan(client, w, app_idx, start, pairs, minutes=minutes)
    assert r.status_code == 409, r.text
    assert r.json()["code"] == code, r.json()
    assert r.json()["message"]
    return r.json()


def test_conflicts_are_rejected_with_409(client, w):  # noqa: F811
    planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    _conflict(client, w, 1, at(w.day, 10, 30), [("archi", "amel")], "assessor_double_booked")
    _conflict(client, w, 1, at(w.day, 10), [("bdd", "amel")], "assessor_without_skill")
    _conflict(client, w, 0, at(w.day, 10, 30), [("bdd", "chafia")], "candidate_overlap")
    _conflict(client, w, 1, at(w.day, 16, 30), [("bdd", "chafia")], "outside_working_hours")
    # Available day only: the day after day2 nobody declared availability
    later = w.day2 + timedelta(days=7)
    body = _conflict(client, w, 1, at(later, 10), [("bdd", "chafia")], "assessor_unavailable")
    assert body["details"][0]["assessor_id"] == w.uid("chafia")


def test_conflict_details_list_every_problem(client, w):  # noqa: F811
    planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    body = _conflict(
        client, w, 0, at(w.day, 10), [("archi", "amel"), ("bdd", "amel")], "assessor_double_booked"
    )
    codes = {d["code"] for d in body["details"]}
    assert codes == {"assessor_without_skill", "assessor_double_booked", "candidate_overlap"}


def test_check_endpoint_reports_without_saving(client, w, db):  # noqa: F811
    planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    r = client.post(
        f"/evaluation/applications/{w.apps[1].public_id}/interviews/check",
        json=w.plan_body(at(w.day, 10), [("archi", "amel")]),
        headers=w.h["ie"],
    )
    assert r.status_code == 200
    assert r.json()["ok"] is False
    assert [c["code"] for c in r.json()["conflicts"]] == ["assessor_double_booked"]
    ok = client.post(
        f"/evaluation/applications/{w.apps[1].public_id}/interviews/check",
        json=w.plan_body(at(w.day, 14), [("archi", "amel")]),
        headers=w.h["ie"],
    ).json()
    assert ok == {"ok": True, "conflicts": []}
    assert len(db.scalars(select(Interview)).all()) == 1


def test_only_shortlisted_applications_can_be_scheduled(client, w, db):  # noqa: F811
    from sqlalchemy import update

    from app.models import Application

    db.execute(update(Application).where(Application.id == w.apps[2].id).values(status="received"))
    db.commit()
    r = plan(client, w, 2, at(w.day, 10), [("archi", "amel")])
    assert r.status_code == 409 and r.json()["code"] == "not_shortlisted"


def test_validation_errors_are_field_level(client, w):  # noqa: F811
    body = w.plan_body(at(w.day, 10), [("archi", "amel")])
    body["duration_minutes"] = 5
    body["assignments"].append(dict(body["assignments"][0]))
    r = client.post(
        f"/evaluation/applications/{w.apps[0].public_id}/interviews", json=body, headers=w.h["ie"]
    )
    assert r.status_code == 422
    paths = {d["path"] for d in r.json()["details"]}
    assert "body.duration_minutes" in paths and "body.assignments" in paths
    body = w.plan_body(at(w.day, 10), [("archi", "amel")])
    body["assignments"][0]["skill_id"] = "skl_unknown"
    r = client.post(
        f"/evaluation/applications/{w.apps[0].public_id}/interviews", json=body, headers=w.h["ie"]
    )
    assert r.status_code == 422
    assert r.json()["details"] == [{"path": "body.assignments.0.skill_id", "code": "unknown_skill"}]


def test_only_the_internal_evaluator_plans(client, w):  # noqa: F811
    body = w.plan_body(at(w.day, 10), [("archi", "amel")])
    url = f"/evaluation/applications/{w.apps[0].public_id}/interviews"
    for who in ("amel", "manager"):
        r = client.post(url, json=body, headers=w.h[who])
        assert r.status_code == 403 and r.json()["code"] == "wrong_role"
        assert client.get("/evaluation/dashboard", headers=w.h[who]).status_code == 403
    assert client.post(url, json=body).status_code == 401


def test_evaluator_not_assigned_to_the_request_sees_nothing(client, w, make_user, auth):  # noqa: F811
    from app.models import Role

    other = auth(make_user(Role.INTERNAL_EVALUATOR))
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    assert client.get(f"/evaluation/interviews/{iv['id']}", headers=other).status_code == 404
    r = client.post(
        f"/evaluation/applications/{w.apps[1].public_id}/interviews",
        json=w.plan_body(at(w.day, 14), [("archi", "amel")]),
        headers=other,
    )
    assert r.status_code == 404
    assert client.get("/evaluation/interviews", headers=other).json()["total"] == 0


def test_interview_list_filters_and_pagination(client, w):  # noqa: F811
    planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    planned(client, w, 1, at(w.day, 14), [("bdd", "chafia")])
    planned(client, w, 2, at(w.day2, 9), [("archi", "amel")])
    h = w.h["ie"]
    page = client.get("/evaluation/interviews?page_size=2", headers=h).json()
    assert page["total"] == 3 and len(page["items"]) == 2
    assert page["items"][0]["starts_at"] <= page["items"][1]["starts_at"]
    by_amel = client.get(f"/evaluation/interviews?assessor_id={w.uid('amel')}", headers=h).json()
    assert by_amel["total"] == 2
    q = client.get("/evaluation/interviews?q=candidat 2", headers=h).json()
    assert [i["candidate"]["full_name"] for i in q["items"]] == ["Candidat 2"]
    day2 = client.get(
        "/evaluation/interviews", headers=h, params={"date_from": at(w.day2, 0).isoformat()}
    ).json()
    assert day2["total"] == 1
    assert client.get("/evaluation/interviews?status=evaluated", headers=h).json()["total"] == 0
    assert client.get("/evaluation/interviews?sort=bogus", headers=h).status_code == 422


def test_dashboard_queues(client, w):  # noqa: F811
    from tests.stage7 import move_to_past

    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel"), ("bdd", "chafia")])
    move_to_past(iv["id"])
    d = client.get("/evaluation/dashboard", headers=w.h["ie"]).json()
    assert [a["candidate"]["full_name"] for a in d["to_schedule"]] == ["Candidat 2", "Candidat 3"]
    assert d["to_reschedule"] == []
    [pending] = d["pending_evaluations"]
    assert (pending["submitted"], pending["expected"]) == (0, 2)
    assert {m["full_name"] for m in pending["missing_assessors"]} == {"Amel", "Chafia"}


def test_reminder_emails_only_missing_assessors(client, w, mail):  # noqa: F811
    from tests.stage7 import move_to_past

    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel"), ("bdd", "chafia")])
    r = client.post(f"/evaluation/interviews/{iv['id']}/remind", headers=w.h["ie"])
    assert r.status_code == 409  # not started yet
    move_to_past(iv["id"])
    mail.outbox.clear()
    r = client.post(f"/evaluation/interviews/{iv['id']}/remind", headers=w.h["ie"])
    assert r.json() == {"reminded": 2}
    assert len(mail.outbox) == 2 and all("évaluation" in m["subject"] for m in mail.outbox)


def test_assessor_directory_and_skill_edit(client, w, db):  # noqa: F811
    planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    h = w.h["ie"]
    page = client.get(f"/evaluation/assessors?skill_id={w.sid('bdd')}", headers=h).json()
    assert [a["full_name"] for a in page["items"]] == ["Brahim", "Chafia"]
    amel = client.get("/evaluation/assessors?q=amel", headers=h).json()["items"][0]
    assert amel["upcoming_interviews"] == 1
    assert len(amel["availabilities"]) == 2
    r = client.put(
        f"/evaluation/assessors/{w.uid('chafia')}/skills",
        json={
            "skills": [
                {"skill_id": w.sid("bdd"), "level": 3},
                {"skill_id": w.sid("bi"), "level": 5},
            ]
        },
        headers=h,
    )
    assert r.status_code == 200
    assert {(s["label"], s["level"]) for s in r.json()["skills"]} == {
        ("Bases de données", 3),
        ("Power BI", 5),
    }
    assert db.scalar(select(AuditLog).where(AuditLog.action == "assessor_skills_updated"))
    r = client.put(
        f"/evaluation/assessors/{w.uid('chafia')}/skills",
        json={"skills": [{"skill_id": w.sid("bdd"), "level": 6}]},
        headers=h,
    )
    assert r.status_code == 422
    assert (
        client.put(
            f"/evaluation/assessors/{w.evaluator.public_id}/skills", json={"skills": []}, headers=h
        ).status_code
        == 404
    )


def test_skills_catalogue(client, w):  # noqa: F811
    labels = [s["label"] for s in client.get("/evaluation/skills", headers=w.h["amel"]).json()]
    assert "Bases de données" in labels
    r = client.post("/evaluation/skills", json={"label": "Python"}, headers=w.h["ie"])
    assert r.status_code == 201
    dup = client.post("/evaluation/skills", json={"label": "python"}, headers=w.h["ie"])
    assert dup.status_code == 409
    assert (
        client.post("/evaluation/skills", json={"label": "Go"}, headers=w.h["amel"]).status_code
        == 403
    )


def test_update_and_cancel(client, w, db):  # noqa: F811
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    h = w.h["ie"]
    r = client.patch(
        f"/evaluation/interviews/{iv['id']}",
        json={"version": iv["version"], "location": "https://meet.example/abc"},
        headers=h,
    )
    assert r.status_code == 200 and r.json()["location"] == "https://meet.example/abc"
    stale = client.patch(
        f"/evaluation/interviews/{iv['id']}",
        json={"version": iv["version"], "type": "hr"},
        headers=h,
    )
    assert stale.status_code == 409 and stale.json()["code"] == "stale_version"
    r = client.post(
        f"/evaluation/interviews/{iv['id']}/cancel",
        json={"version": r.json()["version"], "reason": "Poste gelé"},
        headers=h,
    )
    assert r.json()["status"] == "cancelled"
    # the slot is free again
    planned(client, w, 1, at(w.day, 10), [("archi", "amel")])
    assert db.scalar(select(InterviewAssignment).limit(1)) is not None
