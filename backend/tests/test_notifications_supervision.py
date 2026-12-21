"""Notifications API, stage 1-4 notifications, HR audit and e-mail logs, reminders API, CORS."""

from sqlalchemy import select

from app.models import Notification, Role
from tests.helpers import approved_request, assign, create_request, submit
from tests.stage7 import at, planned, w  # noqa: F401


def _kinds(client, headers) -> list[str]:
    r = client.get("/notifications", headers=headers)
    assert r.status_code == 200, r.text
    return [n["kind"] for n in r.json()["items"]]


def test_stage_1_to_4_notifications(client, make_user, auth):
    manager, hr, recruiter = make_user(Role.MANAGER), make_user(Role.HR), make_user(Role.RECRUITER)
    mh, hh, rh = auth(manager), auth(hr), auth(recruiter)
    req = create_request(client, mh)
    assert submit(client, mh, req).status_code == 200
    assert _kinds(client, hh) == ["request_submitted"]
    assert _kinds(client, mh) == []  # never told about his own action
    req = client.get(f"/requests/{req['id']}", headers=hh).json()
    r = client.post(
        f"/requests/{req['id']}/review/return",
        json={"version": req["version"], "comment": "Préciser le budget"},
        headers=hh,
    )
    assert r.status_code == 200, r.text
    items = client.get("/notifications", headers=mh).json()["items"]
    assert items[0]["kind"] == "request_returned"
    assert "Préciser le budget" in items[0]["message"]
    req2 = approved_request(client, mh, hh)
    assert assign(client, hh, recruiter, req2, "recruiter").status_code == 201
    assert "assignment_created" in _kinds(client, rh)
    p = client.post(f"/requests/{req2['id']}/posting", headers=rh).json()
    p = client.patch(
        f"/requests/{req2['id']}/posting",
        json={"version": p["version"], "employment_terms": "CDI"},
        headers=rh,
    ).json()
    client.post(
        f"/requests/{req2['id']}/posting/submit", json={"version": p["version"]}, headers=rh
    )
    assert "posting_submitted" in _kinds(client, hh)


def test_notifications_api_is_per_user(client, make_user, auth, db):
    a, b = make_user(Role.RECRUITER), make_user(Role.ASSESSOR)
    for i in range(3):
        db.add(
            Notification(
                user_id=a.id,
                kind="k",
                entity_type="request",
                entity_ref=f"req_{i}",
                message=f"m{i}",
            )
        )
    db.commit()
    ah, bh = auth(a), auth(b)
    page = client.get("/notifications", headers=ah).json()
    assert page["total"] == 3 and page["unread"] == 3
    first = page["items"][0]["id"]
    assert client.post(f"/notifications/{first}/read", headers=bh).status_code == 404
    r = client.post(f"/notifications/{first}/read", headers=ah)
    assert r.status_code == 200 and r.json()["read_at"]
    assert client.get("/notifications/unread-count", headers=ah).json() == {"unread": 2}
    assert len(client.get("/notifications?unread_only=true", headers=ah).json()["items"]) == 2
    assert client.post("/notifications/read-all", headers=ah).json() == {"marked": 2}
    assert client.get("/notifications", headers=bh).json()["total"] == 0
    assert client.get("/notifications").status_code == 401


def test_audit_log_read_by_hr_only(client, make_user, auth):
    manager, hr = make_user(Role.MANAGER), make_user(Role.HR)
    mh, hh = auth(manager), auth(hr)
    req = create_request(client, mh)
    r = client.get(f"/audit-logs?entity_id={req['id']}", headers=hh)
    assert r.status_code == 200
    item = r.json()["items"][0]
    assert item["action"] == "request_created"
    assert item["actor_id"] == manager.public_id and item["actor_role"] == "manager"
    assert client.get(f"/audit-logs?actor_id={manager.public_id}", headers=hh).json()["total"] >= 1
    assert client.get("/audit-logs?action=nothing_like_this", headers=hh).json()["total"] == 0
    assert client.get("/audit-logs", headers=mh).status_code == 403


def test_email_log_shows_failures(client, make_user, auth, mail):
    manager, hr = make_user(Role.MANAGER), make_user(Role.HR)
    mh, hh = auth(manager), auth(hr)
    mail.fail = True
    req = create_request(client, mh, title=None)
    assert submit(client, mh, req).status_code == 422  # sends the missing-items e-mail
    r = client.get("/email-logs?status=failed", headers=hh)
    assert r.status_code == 200
    page = r.json()
    assert page["total"] == 1 and page["counts"]["failed"] == 1
    entry = page["items"][0]
    assert entry["purpose"] == "missing_attributes"
    assert entry["subject_user_id"] == manager.public_id
    assert client.get(f"/email-logs/{entry['id']}", headers=hh).json()["error"]
    assert client.get("/email-logs/999999", headers=hh).status_code == 404
    assert client.get("/email-logs", headers=mh).status_code == 403


def test_reminders_api(client, w):  # noqa: F811
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    r = client.get(f"/evaluation/reminders?interview_id={iv['id']}", headers=w.h["ie"])
    assert r.status_code == 200, r.text
    reminders = r.json()
    assert len(reminders) == 1 and reminders[0]["status"] == "scheduled"
    rid = reminders[0]["id"]
    assert client.get("/evaluation/reminders", headers=w.h["amel"]).status_code == 403
    r = client.post(f"/evaluation/reminders/{rid}/cancel", json={}, headers=w.h["ie"])
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    r = client.post(f"/evaluation/reminders/{rid}/cancel", json={}, headers=w.h["ie"])
    assert r.status_code == 409
    assert client.get("/evaluation/reminders?status=scheduled", headers=w.h["ie"]).json() == []


def test_cors_preflight_allows_agent_headers(client):
    r = client.options(
        "/requests",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,idempotency-key,x-ai-assisted",
        },
    )
    assert r.status_code == 200, r.text
    allowed = r.headers["access-control-allow-headers"].lower()
    assert "idempotency-key" in allowed and "x-ai-assisted" in allowed


def test_legacy_confirm_route_removed(client):
    assert client.post("/public/candidate/" + "x" * 30 + "/confirm-interview").status_code == 404


def test_notification_rows_have_no_self_notice(db, client, make_user, auth):
    manager, hr = make_user(Role.MANAGER), make_user(Role.HR)
    mh, hh = auth(manager), auth(hr)
    req = approved_request(client, mh, hh)
    assert req["status"] == "approved"
    told = db.scalars(select(Notification.user_id).where(Notification.kind == "request_approved"))
    assert list(told) == [manager.id]
