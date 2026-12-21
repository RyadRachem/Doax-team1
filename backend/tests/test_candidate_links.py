"""Signed candidate links: GET changes nothing, POST acts; expired, tampered and outdated links
are refused; "request another time" is stored and visible to the authorized evaluator only."""

import re
from datetime import timedelta

from sqlalchemy import func, select

from app.core.security import utcnow
from app.models import AuditLog, Interview, Notification, RescheduleRequest, Role
from app.services import links
from tests.stage7 import at, planned, w  # noqa: F401


def _tokens(body: str) -> dict[str, str]:
    return {
        "confirm": re.search(r"/entretien/confirmer/(\S+)", body).group(1),
        "request": re.search(r"/entretien/reporter/(\S+)", body).group(1),
    }


def _state(db, iv_id):
    db.expire_all()
    iv = db.scalar(select(Interview).where(Interview.public_id == iv_id))
    return (
        iv.status,
        iv.version,
        iv.link_version,
        db.scalar(select(func.count()).select_from(AuditLog)),
        db.scalar(select(func.count()).select_from(RescheduleRequest)),
    )


def _invite(client, w, mail):  # noqa: F811
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    return iv, _tokens(mail.outbox[-1]["body"])


def test_get_on_a_link_changes_nothing(client, w, mail, db):  # noqa: F811
    iv, t = _invite(client, w, mail)
    before = _state(db, iv["id"])
    for purpose in ("confirm", "request"):
        r = client.get(f"/public/interview-links/{t[purpose]}")
        assert r.status_code == 200, r.text
        assert r.json()["purpose"] == purpose and r.json()["status"] == "invited"
    assert client.get(f"/public/interview-links/{t['confirm']}").json()["can_confirm"] is True
    assert _state(db, iv["id"]) == before

    r = client.post(f"/public/interview-links/{t['confirm']}/confirm")
    assert r.status_code == 200 and r.json()["status"] == "confirmed"
    assert _state(db, iv["id"])[0] == "confirmed"


def test_tampered_links_are_refused(client, w, mail):  # noqa: F811
    _, t = _invite(client, w, mail)
    encoded, sig = t["confirm"].split(".")
    flipped = ("0" if sig[0] != "0" else "1") + sig[1:]
    for bad in (
        f"{encoded}.{flipped}",  # signature changed
        f"{encoded[:-2]}xx.{sig}",  # payload changed
        "a" * 40 + "." + "b" * 64,  # garbage
    ):
        assert client.get(f"/public/interview-links/{bad}").status_code == 404
        assert client.post(f"/public/interview-links/{bad}/confirm").status_code == 404
    # A link is valid for its own purpose only.
    r = client.post(f"/public/interview-links/{t['request']}/confirm")
    assert r.status_code == 404 and r.json()["code"] == "invalid_link"


def test_expired_links_are_refused(client, w, mail, db):  # noqa: F811
    iv, _ = _invite(client, w, mail)
    row = db.scalar(select(Interview).where(Interview.public_id == iv["id"]))
    expired = links.sign(
        {
            "iid": iv["id"],
            "aid": iv["application_id"],
            "exp": int((utcnow() - timedelta(minutes=1)).timestamp()),
            "purpose": "confirm",
            "version": row.link_version,
        }
    )
    r = client.post(f"/public/interview-links/{expired}/confirm")
    assert r.status_code == 410 and r.json()["code"] == "link_expired"
    assert client.get(f"/public/interview-links/{expired}").status_code == 410


def test_links_expire_at_the_interview_start_at_the_latest(client, w, mail):  # noqa: F811
    _, t = _invite(client, w, mail)
    payload = links.verify(t["confirm"])
    assert payload["exp"] == int(at(w.day, 10).timestamp())  # the interview is in < 14 days


def test_links_issued_before_a_change_are_outdated(client, w, mail):  # noqa: F811
    iv, t = _invite(client, w, mail)
    r = client.patch(
        f"/evaluation/interviews/{iv['id']}",
        json={"version": iv["version"], "location": "Visio : https://meet.example.org/abc"},
        headers=w.h["ie"],
    )
    assert r.status_code == 200, r.text
    for purpose, action in (("confirm", "confirm"), ("request", "request-change")):
        body = {"message": "Autre heure ?"} if purpose == "request" else None
        r = client.post(f"/public/interview-links/{t[purpose]}/{action}", json=body)
        assert r.status_code == 410 and r.json()["code"] == "link_outdated"


def test_links_die_with_a_cancellation(client, w, mail):  # noqa: F811
    iv, t = _invite(client, w, mail)
    client.post(
        f"/evaluation/interviews/{iv['id']}/cancel",
        json={"version": iv["version"], "reason": "Poste gelé"},
        headers=w.h["ie"],
    )
    assert client.get(f"/public/interview-links/{t['confirm']}").status_code == 410


def test_request_another_time_is_stored_and_the_interview_unchanged(client, w, mail, db):  # noqa: F811
    iv, t = _invite(client, w, mail)
    before = _state(db, iv["id"])
    r = client.post(
        f"/public/interview-links/{t['request']}/request-change",
        json={
            "message": "J'ai un examen. Peut-on déplacer l'entretien à jeudi 10:00 ?",
            "preferred_slots": [
                {"starts_at": at(w.day2, 10).isoformat(), "ends_at": at(w.day2, 11).isoformat()}
            ],
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["id"].startswith("rrq_") and r.json()["status"] == "open"
    status, version, link_version, *_ = _state(db, iv["id"])
    assert (status, version, link_version) == before[:3]  # interview untouched
    note = db.scalar(select(Notification).where(Notification.kind == "reschedule_requested"))
    assert note.user_id == w.evaluator.id

    listed = client.get("/evaluation/reschedule-requests", headers=w.h["ie"]).json()
    assert [x["id"] for x in listed] == [r.json()["id"]]
    assert listed[0]["interview_id"] == iv["id"] and "examen" in listed[0]["message"]
    assert listed[0]["preferred_slots"][0]["starts_at"]

    done = client.post(
        f"/evaluation/reschedule-requests/{r.json()['id']}/resolve",
        json={"resolution": "kept", "note": "Horaire maintenu après échange."},
        headers=w.h["ie"],
    )
    assert done.status_code == 200 and done.json()["status"] == "resolved"
    assert done.json()["resolved_by"] == w.evaluator.public_id
    again = client.post(
        f"/evaluation/reschedule-requests/{r.json()['id']}/resolve",
        json={"resolution": "kept"},
        headers=w.h["ie"],
    )
    assert again.status_code == 409
    assert client.get("/evaluation/reschedule-requests", headers=w.h["ie"]).json() == []


def test_unauthorized_users_cannot_read_reschedule_requests(
    client,
    w,  # noqa: F811
    mail,
    make_user,
    auth,
):
    _, t = _invite(client, w, mail)
    rid = client.post(
        f"/public/interview-links/{t['request']}/request-change", json={"message": "Autre jour ?"}
    ).json()["id"]
    stranger = auth(make_user(Role.INTERNAL_EVALUATOR))  # evaluator not assigned to the request
    assert client.get("/evaluation/reschedule-requests", headers=stranger).json() == []
    assert client.get(f"/evaluation/reschedule-requests/{rid}", headers=stranger).status_code == 404
    for who in ("amel", "manager"):
        assert client.get("/evaluation/reschedule-requests", headers=w.h[who]).status_code == 403
        assert (
            client.get(f"/evaluation/reschedule-requests/{rid}", headers=w.h[who]).status_code
            == 403
        )
    assert client.get("/evaluation/reschedule-requests").status_code == 401


def test_link_tokens_never_reach_the_audit_log(client, w, mail, db):  # noqa: F811
    _, t = _invite(client, w, mail)
    client.post(f"/public/interview-links/{t['confirm']}/confirm")
    client.post(f"/public/interview-links/{t['request']}/request-change", json={"message": "x"})
    dump = " ".join(
        str((a.before, a.after, a.entity_id)) for a in db.scalars(select(AuditLog)).all()
    )
    assert t["confirm"].split(".")[1] not in dump and t["request"].split(".")[1] not in dump
    assert t["confirm"] not in dump


def test_english_cv_gets_an_english_invitation(client, w, mail, db):  # noqa: F811
    from app.models import CandidateDocument, CvProfile

    doc = CandidateDocument(
        application_id=w.apps[0].id,
        doc_type="cv",
        sha256="a" * 64,
        original_filename="cv.pdf",
        content_type="application/pdf",
    )
    db.add(doc)
    db.flush()
    db.add(
        CvProfile(
            application_id=w.apps[0].id,
            document_id=doc.id,
            document_sha256=doc.sha256,
            document_language="en",
            payload_hash="b" * 64,
        )
    )
    db.commit()
    planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    planned(client, w, 1, at(w.day, 14), [("archi", "amel")])  # no CV: French fallback
    assert mail.outbox[0]["subject"].startswith("Doxa: interview invitation")
    assert "Request another time" in mail.outbox[0]["body"]
    assert mail.outbox[1]["subject"].startswith("Doxa : invitation")
