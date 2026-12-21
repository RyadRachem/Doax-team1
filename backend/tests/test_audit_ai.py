"""Audit: actor role, AI-assisted indicator and operation key; the header grants nothing."""

from sqlalchemy import select

from app.models import AuditLog, Role


def test_ai_header_is_recorded_and_grants_nothing(client, make_user, auth, db):
    hr = make_user(Role.HR)
    h = auth(hr) | {"X-AI-Assisted": "true", "Idempotency-Key": "act_123"}
    r = client.post(
        "/users",
        json={"full_name": "Nouvel Assesseur", "email": "new@example.org", "role": "assessor"},
        headers=h,
    )
    assert r.status_code == 201, r.text
    row = db.scalar(select(AuditLog).where(AuditLog.action == "user_created"))
    assert row.ai_assisted is True and row.actor_role == "hr" and row.operation_key == "act_123"

    manager = make_user(Role.MANAGER)
    denied = client.get("/users", headers=auth(manager) | {"X-AI-Assisted": "true"})
    assert denied.status_code == 403


def test_without_header_the_change_is_not_ai_assisted(client, make_user, auth, db):
    hr = make_user(Role.HR)
    r = client.post(
        "/users",
        json={"full_name": "Autre", "email": "other@example.org", "role": "recruiter"},
        headers=auth(hr),
    )
    assert r.status_code == 201
    row = db.scalar(select(AuditLog).where(AuditLog.action == "user_created"))
    assert row.ai_assisted is False and row.operation_key is None
