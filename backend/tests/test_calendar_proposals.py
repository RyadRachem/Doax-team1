"""Assessor calendar and interview proposal flow: calendar view, busy blocks, available assessors,
conflict rules (409/422), concurrency, accept/decline, withdrawal, unavailabilities, scope."""

import threading
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.database import new_session
from app.core.errors import AppError
from app.core.security import utcnow
from app.models import (
    Assignment,
    AuditLog,
    Interview,
    Notification,
    Role,
    StatusHistory,
)
from app.services.retry import retry_on_deadlock
from tests.stage7 import at, w  # noqa: F401


def body(w, app_idx, start, end, pairs, type_="technical"):  # noqa: F811
    return {
        "application_id": w.apps[app_idx].public_id,
        "type": type_,
        "starts_at": start.isoformat(),
        "ends_at": end.isoformat(),
        "place_or_link": "Salle Atlas, Alger",
        "preparation": "Merci d'apporter une pièce d'identité.",
        "assessors": [{"assessor_id": w.uid(a), "skill_id": w.sid(s)} for s, a in pairs],
    }


def propose(client, w, app_idx, start, end, pairs, headers=None):  # noqa: F811
    return client.post(
        "/evaluator/interviews",
        json=body(w, app_idx, start, end, pairs),
        headers=headers or w.h["ie"],
    )


def proposed(client, w, app_idx, start, end, pairs) -> dict:  # noqa: F811
    r = propose(client, w, app_idx, start, end, pairs)
    assert r.status_code == 201, r.text
    return r.json()


def calendar(client, w, who, day):  # noqa: F811
    r = client.get(
        "/assessor/calendar",
        params={"from": at(day, 0).isoformat(), "to": at(day + timedelta(days=1), 0).isoformat()},
        headers=w.h[who],
    )
    assert r.status_code == 200, r.text
    return r.json()


def answer(client, w, who, iv_id, verb):  # noqa: F811
    return client.post(f"/assessor/interviews/{iv_id}/{verb}", headers=w.h[who])


def unavailable(client, w, who, start, end):  # noqa: F811
    return client.post(
        "/assessor/unavailabilities",
        json={"starts_at": start.isoformat(), "ends_at": end.isoformat(), "reason": "Formation"},
        headers=w.h[who],
    )


def codes(r) -> list[str]:
    return [d["code"] for d in r.json()["details"]]


def iv_status(client, w, iv_id):  # noqa: F811
    return client.get(f"/evaluation/interviews/{iv_id}", headers=w.h["ie"]).json()["status"]


# ---- proposal, tentative event, busy blocks ----


def test_proposal_is_tentative_and_blocks_the_slot(client, w, db):  # noqa: F811
    iv = proposed(client, w, 0, at(w.day, 10), at(w.day, 11), [("archi", "amel")])
    assert iv["status"] == "proposed"
    assert iv["preparation"].startswith("Merci")
    assert [a["response"] for a in iv["assessors"]] == ["pending"]

    events = calendar(client, w, "amel", w.day)
    assert len(events) == 1
    ev = events[0]
    assert {k: ev[k] for k in ("id", "type", "status", "response", "title")} == {
        "id": iv["id"],
        "type": "interview",
        "status": "proposed",
        "response": "pending",
        "title": "Entretien technique",
    }
    # UTC on the wire.
    assert ev["start"].endswith(("Z", "+00:00")) and ev["end"].endswith(("Z", "+00:00"))
    assert datetime.fromisoformat(ev["start"].replace("Z", "+00:00")) == at(w.day, 10)
    assert datetime.fromisoformat(ev["end"].replace("Z", "+00:00")) == at(w.day, 11)
    # No double booking of a tentative slot.
    r = propose(client, w, 1, at(w.day, 10, 30), at(w.day, 11, 30), [("archi", "amel")])
    assert r.status_code == 409 and r.json()["code"] == "assessor_double_booked"

    assert db.scalar(select(AuditLog).where(AuditLog.action == "interview_proposed"))
    note = db.scalar(select(Notification).where(Notification.user_id == w.assessors["amel"].id))
    assert note.kind == "interview_proposed" and note.entity_ref == iv["id"]
    history = db.scalar(select(StatusHistory).where(StatusHistory.to_status == "proposed"))
    assert history.from_status is None


def test_evaluator_sees_busy_blocks_without_candidate_details(client, w):  # noqa: F811
    proposed(client, w, 0, at(w.day, 10), at(w.day, 11), [("archi", "amel")])
    assert unavailable(client, w, "amel", at(w.day, 14), at(w.day, 15)).status_code == 201
    r = client.get(
        f"/evaluator/assessors/{w.uid('amel')}/calendar",
        params={"from": at(w.day, 0).isoformat(), "to": at(w.day, 23).isoformat()},
        headers=w.h["ie"],
    )
    assert r.status_code == 200, r.text
    blocks = r.json()
    assert [b["status"] for b in blocks] == ["proposed", "unavailable"]
    assert all(set(b) == {"start", "end", "status"} for b in blocks)
    for leak in ("Candidat", "candidat1@", "int_", "app_", "Formation", "Salle"):
        assert leak not in r.text
    unknown = client.get(
        "/evaluator/assessors/usr_nope/calendar",
        params={"from": at(w.day, 0).isoformat(), "to": at(w.day, 23).isoformat()},
        headers=w.h["ie"],
    )
    assert unknown.status_code == 404


def test_calendar_range_is_validated(client, w):  # noqa: F811
    r = client.get(
        "/assessor/calendar",
        params={"from": at(w.day, 12).isoformat(), "to": at(w.day, 8).isoformat()},
        headers=w.h["amel"],
    )
    assert r.status_code == 422 and codes(r) == ["end_before_start"]
    r = client.get(
        "/assessor/calendar",
        params={"from": at(w.day, 0).isoformat(), "to": at(w.day + timedelta(days=90), 0)},
        headers=w.h["amel"],
    )
    assert r.status_code == 422


# ---- scope ----


def test_calendar_shows_own_events_only_and_others_are_404(client, w):  # noqa: F811
    iv = proposed(client, w, 0, at(w.day, 10), at(w.day, 11), [("archi", "amel")])
    assert calendar(client, w, "brahim", w.day) == []
    assert answer(client, w, "brahim", iv["id"], "accept").status_code == 404
    assert answer(client, w, "brahim", iv["id"], "decline").status_code == 404
    assert client.get(f"/assessor/interviews/{iv['id']}", headers=w.h["brahim"]).status_code == 404
    assert answer(client, w, "amel", "int_doesnotexist", "accept").status_code == 404


def test_evaluator_outside_the_request_gets_404(client, w, make_user, auth):  # noqa: F811
    stranger = auth(make_user(Role.INTERNAL_EVALUATOR))
    r = propose(client, w, 0, at(w.day, 10), at(w.day, 11), [("archi", "amel")], stranger)
    assert r.status_code == 404


def test_wrong_role_is_403(client, w):  # noqa: F811
    params = {"from": at(w.day, 0).isoformat(), "to": at(w.day, 23).isoformat()}
    assert client.get("/assessor/calendar", params=params, headers=w.h["ie"]).status_code == 403
    r = propose(client, w, 0, at(w.day, 10), at(w.day, 11), [("archi", "amel")], w.h["amel"])
    assert r.status_code == 403 and r.json()["code"] == "wrong_role"
    r = client.get(
        f"/evaluator/assessors/{w.uid('brahim')}/calendar", params=params, headers=w.h["amel"]
    )
    assert r.status_code == 403
    assert (
        client.get(
            "/evaluator/assessors/available",
            params={"start": at(w.day, 10).isoformat(), "end": at(w.day, 11).isoformat()},
            headers=w.h["manager"],
        ).status_code
        == 403
    )


def test_expired_assignment_removes_access(client, w):  # noqa: F811
    iv = proposed(client, w, 0, at(w.day, 10), at(w.day, 11), [("archi", "amel")])
    s = new_session()
    try:
        now = utcnow()
        s.execute(
            update(Assignment)
            .where(Assignment.user_id == w.assessors["amel"].id)
            .values(starts_at=now - timedelta(hours=2), ends_at=now - timedelta(hours=1))
        )
        s.commit()
    finally:
        s.close()
    assert answer(client, w, "amel", iv["id"], "accept").status_code == 404
    assert calendar(client, w, "amel", w.day) == []


# ---- conflict rules ----


def test_each_conflict_rule(client, w):  # noqa: F811
    proposed(client, w, 0, at(w.day, 10), at(w.day, 11), [("archi", "amel")])
    assert unavailable(client, w, "chafia", at(w.day, 13), at(w.day, 15)).status_code == 201

    r = propose(client, w, 1, at(w.day, 10, 30), at(w.day, 11, 30), [("archi", "amel")])
    assert r.status_code == 409 and codes(r) == ["assessor_double_booked"]
    r = propose(client, w, 1, at(w.day, 14), at(w.day, 15), [("bdd", "chafia")])
    assert r.status_code == 409 and codes(r) == ["assessor_unavailable"]
    r = propose(client, w, 0, at(w.day, 10, 30), at(w.day, 11, 30), [("bdd", "chafia")])
    assert r.status_code == 409 and codes(r) == ["candidate_overlap"]
    r = propose(client, w, 1, at(w.day, 16), at(w.day, 17), [("bdd", "chafia")])
    assert r.status_code == 409 and codes(r) == ["outside_working_hours"]
    r = propose(client, w, 1, at(w.day, 8), at(w.day, 9), [("bdd", "chafia")])
    assert r.status_code == 409 and codes(r) == ["outside_working_hours"]  # before 08:30
    r = propose(client, w, 1, at(w.day, 9), at(w.day, 10), [("bdd", "amel")])
    assert r.status_code == 409 and codes(r) == ["assessor_without_skill"]


def test_every_violation_is_listed(client, w):  # noqa: F811
    proposed(client, w, 0, at(w.day, 10), at(w.day, 11), [("archi", "amel")])
    assert unavailable(client, w, "chafia", at(w.day, 9), at(w.day, 12)).status_code == 201
    r = propose(
        client, w, 0, at(w.day, 10, 30), at(w.day, 11, 30), [("archi", "amel"), ("bdd", "chafia")]
    )
    assert r.status_code == 409
    assert r.json()["code"] == "assessor_double_booked"
    assert codes(r) == ["assessor_double_booked", "assessor_unavailable", "candidate_overlap"]
    assert set(r.json()) == {"code", "message", "details", "request_id"}


def test_touching_slots_are_allowed(client, w):  # noqa: F811
    proposed(client, w, 0, at(w.day, 10), at(w.day, 11), [("archi", "amel")])
    proposed(client, w, 1, at(w.day, 11), at(w.day, 12), [("archi", "amel")])  # starts at end
    assert unavailable(client, w, "chafia", at(w.day, 12), at(w.day, 13)).status_code == 201
    proposed(client, w, 2, at(w.day, 13), at(w.day, 14), [("bdd", "chafia")])  # after it ends


def test_past_and_invalid_ranges_are_422(client, w):  # noqa: F811
    past = utcnow() - timedelta(days=1)
    r = propose(client, w, 0, past, past + timedelta(hours=1), [("archi", "amel")])
    assert r.status_code == 422 and codes(r) == ["in_past"]
    r = propose(client, w, 0, at(w.day, 11), at(w.day, 10), [("archi", "amel")])
    assert r.status_code == 422 and r.json()["code"] == "validation_error"
    r = propose(client, w, 0, at(w.day, 10), at(w.day, 10, 5), [("archi", "amel")])
    assert r.status_code == 422  # shorter than 15 minutes


def test_concurrent_proposals_only_one_wins(app, w):  # noqa: F811
    barrier = threading.Barrier(2)
    results: list[int] = []

    def go(app_idx: int) -> None:
        with TestClient(app, raise_server_exceptions=False) as c:
            barrier.wait()
            r = propose(c, w, app_idx, at(w.day, 10), at(w.day, 11), [("archi", "amel")])
            results.append(r.status_code)

    threads = [threading.Thread(target=go, args=(i,)) for i in (0, 1)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [201, 409]
    s = new_session()
    try:
        assert s.scalar(select(func.count()).select_from(Interview)) == 1
    finally:
        s.close()


# ---- answers ----


def test_all_accept_invites_the_candidate_once(client, w, mail, db):  # noqa: F811
    iv = proposed(
        client, w, 0, at(w.day, 10), at(w.day, 11), [("archi", "amel"), ("bdd", "chafia")]
    )
    r = answer(client, w, "amel", iv["id"], "accept")
    assert r.status_code == 200 and r.json()["response"] == "accepted"
    assert r.json()["status"] == "proposed" and mail.outbox == []

    r = answer(client, w, "chafia", iv["id"], "accept")
    assert r.status_code == 200 and r.json()["status"] == "invited"
    assert iv_status(client, w, iv["id"]) == "invited"
    assert len(mail.outbox) == 1 and mail.outbox[0]["to"] == "candidat1@example.org"
    assert "/entretien/confirmer/" in mail.outbox[0]["body"]
    assert [e["status"] for e in calendar(client, w, "amel", w.day)] == ["invited"]

    kinds = set(
        db.scalars(select(Notification.kind).where(Notification.user_id == w.evaluator.id)).all()
    )
    assert kinds == {"proposal_accepted", "interview_invited"}
    moves = db.scalars(select(StatusHistory.to_status).order_by(StatusHistory.id)).all()
    assert moves == ["proposed", "invited"]
    assert db.scalar(select(AuditLog).where(AuditLog.action == "interview_proposal_accepted"))


def test_one_decline_blocks_the_invitation_and_frees_the_slot(client, w, mail, db):  # noqa: F811
    iv = proposed(
        client, w, 0, at(w.day, 10), at(w.day, 11), [("archi", "amel"), ("bdd", "chafia")]
    )
    assert answer(client, w, "amel", iv["id"], "accept").status_code == 200
    r = answer(client, w, "chafia", iv["id"], "decline")
    assert r.status_code == 200 and r.json()["response"] == "declined"
    assert iv_status(client, w, iv["id"]) == "to_reschedule"
    assert mail.outbox == []
    assert calendar(client, w, "chafia", w.day) == []
    # Chafia's slot is free again.
    proposed(client, w, 1, at(w.day, 10), at(w.day, 11), [("bdd", "chafia")])
    note = db.scalar(select(Notification).where(Notification.kind == "proposal_declined"))
    assert note.user_id == w.evaluator.id
    assert db.scalar(select(AuditLog).where(AuditLog.action == "interview_proposal_declined"))


def test_double_answer_and_stale_status_are_409(client, w):  # noqa: F811
    iv = proposed(
        client, w, 0, at(w.day, 10), at(w.day, 11), [("archi", "amel"), ("bdd", "chafia")]
    )
    assert answer(client, w, "amel", iv["id"], "accept").status_code == 200
    again = answer(client, w, "amel", iv["id"], "accept")
    assert again.status_code == 409 and again.json()["code"] == "already_responded"
    assert answer(client, w, "amel", iv["id"], "decline").json()["code"] == "already_responded"

    version = client.get(f"/evaluation/interviews/{iv['id']}", headers=w.h["ie"]).json()["version"]
    cancel = client.post(
        f"/evaluation/interviews/{iv['id']}/cancel",
        json={"version": version, "reason": "Poste gelé"},
        headers=w.h["ie"],
    )
    assert cancel.status_code == 200, cancel.text
    stale = answer(client, w, "chafia", iv["id"], "accept")
    assert stale.status_code == 409 and stale.json()["code"] == "invalid_status"


def test_withdraw_after_invitation_needs_a_reason(client, w, db):  # noqa: F811
    iv = proposed(client, w, 0, at(w.day, 10), at(w.day, 11), [("archi", "amel")])
    assert answer(client, w, "amel", iv["id"], "accept").json()["status"] == "invited"
    url = f"/assessor/interviews/{iv['id']}/withdraw"
    assert client.post(url, json={}, headers=w.h["amel"]).status_code == 422
    assert client.post(url, json={"reason": " "}, headers=w.h["amel"]).status_code == 422
    r = client.post(url, json={"reason": "Malade"}, headers=w.h["amel"])
    assert r.status_code == 200, r.text
    assert iv_status(client, w, iv["id"]) == "to_reschedule"
    note = db.scalar(select(Notification).where(Notification.kind == "assessor_withdrew"))
    assert note.user_id == w.evaluator.id and "Malade" in note.message


# ---- unavailabilities ----


def test_unavailability_blocks_proposals_and_deleting_frees_the_slot(client, w, db):  # noqa: F811
    r = unavailable(client, w, "chafia", at(w.day, 10), at(w.day, 12))
    assert r.status_code == 201 and r.json()["id"].startswith("una_")
    una = r.json()["id"]
    assert [e["type"] for e in calendar(client, w, "chafia", w.day)] == ["unavailability"]

    blocked = propose(client, w, 0, at(w.day, 10, 30), at(w.day, 11, 30), [("bdd", "chafia")])
    assert blocked.status_code == 409 and codes(blocked) == ["assessor_unavailable"]

    other = client.delete(f"/assessor/unavailabilities/{una}", headers=w.h["amel"])
    assert other.status_code == 404
    assert (
        client.delete(f"/assessor/unavailabilities/{una}", headers=w.h["chafia"]).status_code == 204
    )
    proposed(client, w, 0, at(w.day, 10, 30), at(w.day, 11, 30), [("bdd", "chafia")])

    actions = set(db.scalars(select(AuditLog.action)).all())
    assert {"unavailability_created", "unavailability_deleted"} <= actions


def test_unavailability_rules(client, w):  # noqa: F811
    proposed(client, w, 0, at(w.day, 10), at(w.day, 11), [("bdd", "chafia")])
    r = unavailable(client, w, "chafia", at(w.day, 9), at(w.day, 12))
    assert r.status_code == 409 and r.json()["code"] == "overlaps_interview"
    assert unavailable(client, w, "chafia", at(w.day, 13), at(w.day, 14)).status_code == 201
    r = unavailable(client, w, "chafia", at(w.day, 13, 30), at(w.day, 15))
    assert r.status_code == 409 and r.json()["code"] == "unavailability_overlap"
    past = utcnow() - timedelta(days=2)
    assert unavailable(client, w, "chafia", past, past + timedelta(hours=1)).status_code == 422
    assert unavailable(client, w, "chafia", at(w.day, 15), at(w.day, 14)).status_code == 422


# ---- available assessors ----


def test_available_assessors_match_skills_and_sort(client, w):  # noqa: F811
    proposed(client, w, 0, at(w.day, 10), at(w.day, 11), [("archi", "amel")])  # Amel busy
    r = client.get(
        "/evaluator/assessors/available",
        params={
            "start": at(w.day, 10).isoformat(),
            "end": at(w.day, 11).isoformat(),
            "skills": "  architecture   LOGICIELLE , BASES DE DONNÉES",
        },
        headers=w.h["ie"],
    )
    assert r.status_code == 200, r.text
    got = [(a["full_name"], a["matches"]) for a in r.json()]
    assert got == [("Brahim", 2), ("Chafia", 1), ("Djamel", 1)]
    assert [s["label"] for s in r.json()[0]["matched_skills"]] == [
        "Architecture logicielle",
        "Bases de données",
    ]

    assert unavailable(client, w, "brahim", at(w.day, 9), at(w.day, 12)).status_code == 201
    r = client.get(
        "/evaluator/assessors/available",
        params={
            "start": at(w.day, 10).isoformat(),
            "end": at(w.day, 11).isoformat(),
            "skills": "Power BI",
        },
        headers=w.h["ie"],
    )
    assert [a["full_name"] for a in r.json()] == ["Djamel"]
    # Touching slot: Amel is free right after her interview.
    r = client.get(
        "/evaluator/assessors/available",
        params={
            "start": at(w.day, 11).isoformat(),
            "end": at(w.day, 12).isoformat(),
            "skills": "Architecture logicielle",
        },
        headers=w.h["ie"],
    )
    assert "Amel" in [a["full_name"] for a in r.json()]


# ---- deadlock retry (unit) ----


class _Deadlock(Exception):
    sqlstate = "40P01"


def _deadlock() -> DBAPIError:
    return DBAPIError("SELECT 1", {}, _Deadlock())


def test_deadlock_is_retried_once():
    calls = {"n": 0}

    def work():
        calls["n"] += 1
        if calls["n"] == 1:
            raise _deadlock()
        return "ok"

    assert retry_on_deadlock(Session(), work) == "ok" and calls["n"] == 2


def test_second_deadlock_gives_409():
    def work():
        raise _deadlock()

    with pytest.raises(AppError) as err:
        retry_on_deadlock(Session(), work)
    assert err.value.status_code == 409 and err.value.code == "concurrent_update"


def test_replacing_a_declined_assessor_restarts_the_proposal(client, w, mail):  # noqa: F811
    iv = proposed(client, w, 0, at(w.day, 10), at(w.day, 11), [("bdd", "chafia")])
    assert answer(client, w, "chafia", iv["id"], "decline").status_code == 200
    version = client.get(f"/evaluation/interviews/{iv['id']}", headers=w.h["ie"]).json()["version"]
    r = client.post(
        "/evaluation/replanning/apply",
        json={
            "changes": [
                {
                    "interview_id": iv["id"],
                    "version": version,
                    "option": "replace",
                    "assignments": [{"skill_id": w.sid("bdd"), "assessor_id": w.uid("brahim")}],
                }
            ]
        },
        headers=w.h["ie"],
    )
    assert r.status_code == 200, r.text
    # Never invited: the new assessor is asked first, the candidate is not e-mailed yet.
    assert iv_status(client, w, iv["id"]) == "proposed" and mail.outbox == []
    assert [e["response"] for e in calendar(client, w, "brahim", w.day)] == ["pending"]
    assert answer(client, w, "brahim", iv["id"], "accept").json()["status"] == "invited"
    assert len(mail.outbox) == 1
