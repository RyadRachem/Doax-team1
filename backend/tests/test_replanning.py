"""Withdrawal and replanning: option A (replace on the same slot, candidate not notified) and
option B (new slot, new token, exactly one e-mail per affected candidate), applied atomically."""

from sqlalchemy import select

from app.models import AuditLog, Interview
from tests.stage7 import at, move_to_past, planned, token_from, w  # noqa: F401


def _withdraw(client, w, iv, who, reason="Formation imprévue"):  # noqa: F811
    return client.post(
        f"/assessor/interviews/{iv['id']}/withdraw", json={"reason": reason}, headers=w.h[who]
    )


def _iv(client, w, iv):  # noqa: F811
    return client.get(f"/evaluation/interviews/{iv['id']}", headers=w.h["ie"]).json()


def _apply(client, w, changes, dry_run=False):  # noqa: F811
    return client.post(
        "/evaluation/replanning/apply",
        json={"changes": changes, "dry_run": dry_run},
        headers=w.h["ie"],
    )


def test_withdrawal_flags_the_interview_and_feeds_the_queue(client, w, db):  # noqa: F811
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel"), ("bdd", "chafia")])
    r = _withdraw(client, w, iv, "amel")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "to_reschedule"
    got = _iv(client, w, iv)
    amel = next(a for a in got["assessors"] if a["assessor_name"] == "Amel")
    assert amel["status"] == "withdrawn" and amel["withdrawal_reason"] == "Formation imprévue"
    assert (got["evaluations_expected"]) == 1  # history kept, Amel no longer expected
    # Amel no longer sees it; it is in the evaluator's queues
    assert client.get(f"/assessor/interviews/{iv['id']}", headers=w.h["amel"]).status_code == 404
    dash = client.get("/evaluation/dashboard", headers=w.h["ie"]).json()
    assert [i["id"] for i in dash["to_reschedule"]] == [iv["id"]]
    [item] = client.get("/evaluation/replanning", headers=w.h["ie"]).json()
    [vacancy] = item["vacancies"]
    assert vacancy["skill_label"] == "Architecture logicielle"
    assert vacancy["withdrawn_assessor"]["full_name"] == "Amel"
    # Amel (who withdrew) is not proposed again; Brahim and Djamel (level 3) are
    assert [s["full_name"] for s in vacancy["suggestions"]] == ["Brahim", "Djamel"]
    assert db.scalar(select(AuditLog).where(AuditLog.action == "interview_assessor_withdrew"))


def test_withdrawal_rules(client, w):  # noqa: F811
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    assert _withdraw(client, w, iv, "chafia").status_code == 404
    r = client.post(
        f"/assessor/interviews/{iv['id']}/withdraw", json={"reason": " "}, headers=w.h["amel"]
    )
    assert r.status_code == 422
    move_to_past(iv["id"])
    past = _withdraw(client, w, iv, "amel")
    assert past.status_code == 409 and past.json()["code"] == "interview_not_in_future"


def test_option_a_replace_same_slot_without_notifying_the_candidate(client, w, mail):  # noqa: F811
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel"), ("bdd", "chafia")])
    client.post(f"/public/candidate/{token_from(mail.outbox[0]['body'])}/confirm-interview")
    _withdraw(client, w, iv, "amel")
    mail.outbox.clear()
    version = _iv(client, w, iv)["version"]
    r = _apply(
        client,
        w,
        [
            {
                "interview_id": iv["id"],
                "version": version,
                "option": "replace",
                "assignments": [{"skill_id": w.sid("archi"), "assessor_id": w.uid("brahim")}],
            }
        ],
    )
    assert r.status_code == 200, r.text
    [item] = r.json()["items"]
    assert item["candidate_notified"] is False
    assert item["before"]["status"] == "to_reschedule" and item["after"]["status"] == "confirmed"
    assert {a["assessor_name"] for a in item["before"]["assessors"]} == {"Chafia"}
    assert {a["assessor_name"] for a in item["after"]["assessors"]} == {"Brahim", "Chafia"}
    assert item["after"]["starts_at"] == item["before"]["starts_at"]
    assert mail.outbox == []
    assert r.json()["emails_queued"] == 0
    assert client.get("/evaluation/replanning", headers=w.h["ie"]).json() == []


def test_option_a_goes_back_to_invited_when_never_confirmed(client, w):  # noqa: F811
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    _withdraw(client, w, iv, "amel")
    r = _apply(
        client,
        w,
        [
            {
                "interview_id": iv["id"],
                "version": _iv(client, w, iv)["version"],
                "option": "replace",
                "assignments": [{"skill_id": w.sid("archi"), "assessor_id": w.uid("djamel")}],
            }
        ],
    )
    assert r.json()["items"][0]["after"]["status"] == "invited"


def test_option_b_new_slot_new_token_one_email(client, w, mail, db):  # noqa: F811
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel"), ("bdd", "chafia")])
    old_token = token_from(mail.outbox[0]["body"])
    client.post(f"/public/candidate/{old_token}/confirm-interview")
    _withdraw(client, w, iv, "chafia")
    mail.outbox.clear()
    r = _apply(
        client,
        w,
        [
            {
                "interview_id": iv["id"],
                "version": _iv(client, w, iv)["version"],
                "option": "reschedule",
                "starts_at": at(w.day2, 9).isoformat(),
                "assignments": [{"skill_id": w.sid("bdd"), "assessor_id": w.uid("brahim")}],
            }
        ],
    )
    assert r.status_code == 200, r.text
    [item] = r.json()["items"]
    assert item["after"]["status"] == "invited" and item["candidate_notified"] is True
    assert item["after"]["starts_at"] == at(w.day2, 9).isoformat()
    assert [m["to"] for m in mail.outbox] == ["candidat1@example.org"]
    assert "nouvel horaire" in mail.outbox[0]["subject"]
    # the old token no longer works, the new one does
    assert client.post(f"/public/candidate/{old_token}/confirm-interview").status_code == 404
    new_token = token_from(mail.outbox[0]["body"])
    assert (
        client.post(f"/public/candidate/{new_token}/confirm-interview").json()["status"]
        == "confirmed"
    )
    # the old slot is released: Amel can be booked there again
    planned(client, w, 1, at(w.day, 10), [("archi", "amel")])
    assert db.scalar(select(AuditLog).where(AuditLog.action == "interview_replanned"))


def test_period_withdrawal_and_one_email_per_candidate(client, w, mail):  # noqa: F811
    """Djamel withdraws from an afternoon: three interviews impacted, two of them for the same
    candidate. Rescheduling all of them sends exactly one e-mail per candidate."""
    a = planned(client, w, 0, at(w.day, 13), [("com", "djamel")])
    b = planned(client, w, 0, at(w.day, 15), [("bi", "djamel")], type_="situational")
    c = planned(client, w, 1, at(w.day, 14), [("com", "djamel")])
    keep = planned(client, w, 2, at(w.day, 9), [("com", "djamel")])  # morning, not impacted
    r = client.post(
        "/assessor/withdrawals",
        headers=w.h["djamel"],
        json={
            "starts_at": at(w.day, 12).isoformat(),
            "ends_at": at(w.day, 17).isoformat(),
            "reason": "Rendez-vous médical",
        },
    )
    assert r.status_code == 200, r.text
    assert set(r.json()["withdrawn_interviews"]) == {a["id"], b["id"], c["id"]}
    assert r.json()["availability_removed"] is True
    assert _iv(client, w, keep)["status"] == "invited"
    queue = client.get("/evaluation/replanning", headers=w.h["ie"]).json()
    assert {q["interview"]["id"] for q in queue} == {a["id"], b["id"], c["id"]}
    # Djamel's afternoon is no longer available, so he is not suggested for it
    for q in queue:
        for v in q["vacancies"]:
            assert "Djamel" not in [s["full_name"] for s in v["suggestions"]]

    mail.outbox.clear()
    changes = [
        {
            "interview_id": x["id"],
            "version": _iv(client, w, x)["version"],
            "option": "reschedule",
            "starts_at": at(w.day2, h).isoformat(),
            "assignments": [{"skill_id": w.sid(skill), "assessor_id": w.uid("djamel")}],
        }
        for x, h, skill in ((a, 9, "com"), (b, 11, "bi"), (c, 14, "com"))
    ]
    preview = _apply(client, w, changes, dry_run=True)
    assert preview.status_code == 200 and preview.json()["applied"] is False
    assert len(preview.json()["items"]) == 3 and mail.outbox == []
    assert _iv(client, w, a)["status"] == "to_reschedule"  # nothing saved

    r = _apply(client, w, changes)
    assert r.status_code == 200, r.text
    assert r.json()["emails_queued"] == 2
    assert sorted(m["to"] for m in mail.outbox) == [
        "candidat1@example.org",
        "candidat2@example.org",
    ]
    one = next(m for m in mail.outbox if m["to"] == "candidat1@example.org")
    assert one["body"].count("/entretien/confirmer/") == 2  # both interviews in one e-mail


def test_replanning_is_all_or_nothing(client, w, mail, db):  # noqa: F811
    a = planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    b = planned(client, w, 1, at(w.day, 14), [("bdd", "chafia")])
    _withdraw(client, w, a, "amel")
    _withdraw(client, w, b, "chafia")
    mail.outbox.clear()
    r = _apply(
        client,
        w,
        [
            {
                "interview_id": a["id"],
                "version": _iv(client, w, a)["version"],
                "option": "replace",
                "assignments": [{"skill_id": w.sid("archi"), "assessor_id": w.uid("brahim")}],
            },
            # Amel lacks the bdd skill: the whole set is refused
            {
                "interview_id": b["id"],
                "version": _iv(client, w, b)["version"],
                "option": "replace",
                "assignments": [{"skill_id": w.sid("bdd"), "assessor_id": w.uid("amel")}],
            },
        ],
    )
    assert r.status_code == 409 and r.json()["code"] == "assessor_without_skill"
    assert r.json()["details"][0]["interview_id"] == b["id"]
    statuses = db.scalars(select(Interview.status).order_by(Interview.id)).all()
    assert statuses == ["to_reschedule", "to_reschedule"]
    assert mail.outbox == []


def test_replacement_must_fill_the_vacancy_and_versions_are_checked(client, w):  # noqa: F811
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel"), ("bdd", "chafia")])
    _withdraw(client, w, iv, "amel")
    v = _iv(client, w, iv)["version"]
    r = _apply(client, w, [{"interview_id": iv["id"], "version": v, "option": "replace"}])
    assert r.status_code == 409 and r.json()["code"] == "vacancy_not_filled"
    r = _apply(
        client,
        w,
        [
            {
                "interview_id": iv["id"],
                "version": v - 1,
                "option": "replace",
                "assignments": [{"skill_id": w.sid("archi"), "assessor_id": w.uid("brahim")}],
            }
        ],
    )
    assert r.status_code == 409 and r.json()["code"] == "stale_version"
    r = _apply(client, w, [{"interview_id": iv["id"], "version": v, "option": "reschedule"}])
    assert r.status_code == 422  # a new slot is required for option B
    assert client.post(
        "/evaluation/replanning/apply", headers=w.h["amel"], json={"changes": []}
    ).status_code in (403, 422)
