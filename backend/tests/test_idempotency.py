"""Idempotency keys: a retry runs nothing again; a reused key with another payload is refused."""

from sqlalchemy import func, select

from app.models import AuditLog, Interview
from tests.stage7 import at, w  # noqa: F401


def _plan(client, w, key, hour=10, app_idx=0):  # noqa: F811
    return client.post(
        f"/evaluation/applications/{w.apps[app_idx].public_id}/interviews",
        json=w.plan_body(at(w.day, hour), [("archi", "amel")]),
        headers=w.h["ie"] | {"Idempotency-Key": key},
    )


def test_retry_with_the_same_key_sends_and_updates_nothing_twice(client, w, mail, db):  # noqa: F811
    first = _plan(client, w, "act_123")
    assert first.status_code == 201, first.text
    again = _plan(client, w, "act_123")
    assert again.status_code == 201
    assert again.json() == first.json()
    assert db.scalar(select(func.count()).select_from(Interview)) == 1
    assert len(mail.outbox) == 1
    assert (
        db.scalar(
            select(func.count()).select_from(AuditLog).where(AuditLog.action == "interview_planned")
        )
        == 1
    )


def test_same_key_with_another_payload_is_refused(client, w, mail):  # noqa: F811
    assert _plan(client, w, "act_9").status_code == 201
    r = _plan(client, w, "act_9", hour=14, app_idx=1)
    assert r.status_code == 422 and r.json()["code"] == "idempotency_key_reused"
    assert len(mail.outbox) == 1


def test_a_failed_operation_does_not_consume_the_key(client, w):  # noqa: F811
    bad = _plan(client, w, "act_7", hour=20)  # outside working hours: 409
    assert bad.status_code == 409
    assert _plan(client, w, "act_7", hour=20).status_code == 409  # ran again, not replayed
    assert _plan(client, w, "act_8").status_code == 201


def test_keys_are_per_user(client, w, make_user, auth):  # noqa: F811
    from app.models import Role

    assert _plan(client, w, "shared").status_code == 201
    other = make_user(Role.INTERNAL_EVALUATOR)  # not assigned: the key is not his replay
    r = client.post(
        f"/evaluation/applications/{w.apps[1].public_id}/interviews",
        json=w.plan_body(at(w.day, 14), [("archi", "amel")]),
        headers=auth(other) | {"Idempotency-Key": "shared"},
    )
    assert r.status_code == 404


def test_cancel_retry_is_replayed(client, w):  # noqa: F811
    iv = _plan(client, w, "plan-1").json()
    h = w.h["ie"] | {"Idempotency-Key": "cancel-1"}
    body = {"version": iv["version"], "reason": "Poste gelé"}
    r1 = client.post(f"/evaluation/interviews/{iv['id']}/cancel", json=body, headers=h)
    r2 = client.post(f"/evaluation/interviews/{iv['id']}/cancel", json=body, headers=h)
    assert r1.status_code == r2.status_code == 200 and r1.json() == r2.json()
