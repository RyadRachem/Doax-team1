"""Approved candidate messages, approval metadata, content hash integrity, link placeholders,
data accessibility (CV language + interviewer role), and independent email retry."""

from sqlalchemy import func, select

from app.core.security import utcnow
from app.models import (
    AuditLog,
    CandidateDocument,
    CandidateMessage,
    CvProfile,
)
from app.services import links
from app.services.messages import compute_content_sha256
from tests.stage7 import at, planned, token_from, w  # noqa: F401


class _Msg:
    def __init__(self, candidate_id: str, subject: str, body: str):
        self.candidate_id = candidate_id
        self.subject = subject
        self.body = body


def _approval(pending_action_id: str, approved_by: str, msgs: list[dict], approved_at=None):
    digest = compute_content_sha256(
        [_Msg(m["candidate_id"], m["subject"], m["body"]) for m in msgs]
    )
    return {
        "pending_action_id": pending_action_id,
        "approved_by": approved_by,
        "approved_at": (approved_at or utcnow()).isoformat(),
        "content_sha256": digest,
    }


def _iv(client, w, iv):  # noqa: F811
    return client.get(f"/evaluation/interviews/{iv['id']}", headers=w.h["ie"]).json()


def _withdraw(client, w, iv, who, reason="Empêchement"):  # noqa: F811
    return client.post(
        f"/assessor/interviews/{iv['id']}/withdraw", json={"reason": reason}, headers=w.h[who]
    )


def _attach_cv_language(db, app_id: int, lang: str) -> None:
    doc = CandidateDocument(
        application_id=app_id,
        doc_type="cv",
        original_filename="cv.pdf",
        content_type="application/pdf",
        size_bytes=123,
        sha256="a" * 64,
        storage_key=f"cv/{app_id}/{lang}.pdf",
    )
    db.add(doc)
    db.flush()
    db.add(
        CvProfile(
            application_id=app_id,
            document_id=doc.id,
            schema_version="1.0",
            document_sha256=doc.sha256,
            document_language=lang,
            payload_hash="b" * 64,
        )
    )
    db.commit()


def test_data_accessibility_exposes_cv_language_and_assessor_role(client, w, db):  # noqa: F811
    _attach_cv_language(db, w.apps[0].id, "en")
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    got = _iv(client, w, iv)
    assert got["cv_language"] == "en"
    assert got["email_language"] == "en"
    assert got["type"] == "technical"
    assert got["duration_minutes"] == 60
    assert got["location"]
    assert got["assessors"][0]["assessor_role"] == "assessor"
    assert got["assessors"][0]["skill_label"] == "Architecture logicielle"

    # Missing CV language falls back to French
    iv2 = planned(client, w, 1, at(w.day, 14), [("bdd", "chafia")])
    got2 = _iv(client, w, iv2)
    assert got2["cv_language"] is None
    assert got2["email_language"] == "fr"

    # Dashboard exposes language on applications to schedule
    dash = client.get("/evaluation/dashboard", headers=w.h["ie"]).json()
    assert isinstance(dash["to_schedule"], list)
    for app_out in dash["to_schedule"]:
        assert "email_language" in app_out


def test_replace_assessor_same_slot_sends_approved_email_and_fresh_links(
    client,
    w,  # noqa: F811
    mail,
    db,
):
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel"), ("bdd", "chafia")])
    old_confirm = token_from(mail.outbox[0]["body"])
    _withdraw(client, w, iv, "amel")
    mail.outbox.clear()

    got = _iv(client, w, iv)
    cand_id = got["candidate"]["id"]
    msgs = [
        {
            "candidate_id": cand_id,
            "interview_ids": [iv["id"]],
            "kind": "replanning",
            "language": "fr",
            "subject": "Mise à jour de votre entretien",
            "body": (
                "Bonjour, votre évaluateur change.\n"
                "Confirmer : {{confirm_url}}\n"
                "Reporter : {{reschedule_url}}"
            ),
        }
    ]
    approval = _approval("act_replace_1", w.evaluator.public_id, msgs)
    headers = w.h["ie"] | {"X-AI-Assisted": "true", "Idempotency-Key": "act_replace_1"}

    # Preview returns candidate_id and language without persisting or sending
    preview = client.post(
        "/evaluation/replanning/apply",
        json={
            "changes": [
                {
                    "interview_id": iv["id"],
                    "version": got["version"],
                    "option": "replace",
                    "assignments": [{"skill_id": w.sid("archi"), "assessor_id": w.uid("brahim")}],
                }
            ],
            "dry_run": True,
        },
        headers=headers,
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["applied"] is False
    assert preview.json()["items"][0]["candidate_id"] == cand_id
    assert preview.json()["items"][0]["email_language"] == "fr"
    assert mail.outbox == []
    assert _iv(client, w, iv)["status"] == "to_reschedule"

    # Confirmed operation applies replacement AND sends the approved email
    r = client.post(
        "/evaluation/replanning/apply",
        json={
            "changes": [
                {
                    "interview_id": iv["id"],
                    "version": got["version"],
                    "option": "replace",
                    "assignments": [{"skill_id": w.sid("archi"), "assessor_id": w.uid("brahim")}],
                }
            ],
            "approval": approval,
            "messages": msgs,
        },
        headers=headers,
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["applied"] is True
    assert data["emails_queued"] == 1
    assert data["items"][0]["candidate_notified"] is True
    assert data["items"][0]["after"]["starts_at"] == data["items"][0]["before"]["starts_at"]
    assert len(data["messages"]) == 1
    msg_id = data["messages"][0]["id"]

    # Exactly one email delivered with fresh links substituting placeholders
    assert len(mail.outbox) == 1
    sent = mail.outbox[0]
    assert sent["subject"] == "Mise à jour de votre entretien"
    assert "{{confirm_url}}" not in sent["body"]
    assert "/entretien/confirmer/" in sent["body"]
    assert "/entretien/reporter/" in sent["body"]

    # Stored message keeps placeholders (no signed links stored in DB)
    row = db.scalar(select(CandidateMessage).where(CandidateMessage.public_id == msg_id))
    assert row.status == "sent" and row.ai_assisted is True
    assert "{{confirm_url}}" in row.body and "/entretien/confirmer/" not in row.body

    # Old link is invalidated, new link works
    assert client.post(f"/public/interview-links/{old_confirm}/confirm").status_code == 410
    new_token = token_from(sent["body"])
    assert (
        client.post(f"/public/interview-links/{new_token}/confirm").json()["status"] == "confirmed"
    )

    # Audit log records AI-assisted flag and approval metadata
    aud = db.scalar(select(AuditLog).where(AuditLog.action == "interview_replanned"))
    assert aud.ai_assisted is True
    assert aud.operation_key == "act_replace_1"
    assert aud.after["approval"]["pending_action_id"] == "act_replace_1"

    # Replaying with the same Idempotency-Key returns the saved response and sends nothing twice
    replay = client.post(
        "/evaluation/replanning/apply",
        json={
            "changes": [
                {
                    "interview_id": iv["id"],
                    "version": got["version"],
                    "option": "replace",
                    "assignments": [{"skill_id": w.sid("archi"), "assessor_id": w.uid("brahim")}],
                }
            ],
            "approval": approval,
            "messages": msgs,
        },
        headers=headers,
    )
    assert replay.status_code == 200
    assert replay.json() == data
    assert len(mail.outbox) == 1


def test_grouped_reschedule_sends_exactly_one_approved_email_per_candidate(
    client,
    w,  # noqa: F811
    mail,
    db,
):
    _attach_cv_language(db, w.apps[0].id, "en")
    a = planned(client, w, 0, at(w.day, 13), [("com", "djamel")])
    b = planned(client, w, 0, at(w.day, 15), [("bi", "djamel")], type_="situational")
    _withdraw(client, w, a, "djamel")
    _withdraw(client, w, b, "djamel")
    mail.outbox.clear()

    cand_id = _iv(client, w, a)["candidate"]["id"]
    msgs = [
        {
            "candidate_id": cand_id,
            "interview_ids": [a["id"], b["id"]],
            "kind": "replanning",
            "language": "en",
            "subject": "Updated schedule for your interviews",
            "body": (
                f"First: {{{{confirm_url:{a['id']}}}}} / {{{{reschedule_url:{a['id']}}}}}\n"
                f"Second: {{{{confirm_url:{b['id']}}}}} / {{{{reschedule_url:{b['id']}}}}}"
            ),
        }
    ]
    approval = _approval("act_group_1", w.evaluator.public_id, msgs)
    r = client.post(
        "/evaluation/replanning/apply",
        json={
            "changes": [
                {
                    "interview_id": a["id"],
                    "version": _iv(client, w, a)["version"],
                    "option": "reschedule",
                    "starts_at": at(w.day2, 9).isoformat(),
                    "assignments": [{"skill_id": w.sid("com"), "assessor_id": w.uid("djamel")}],
                },
                {
                    "interview_id": b["id"],
                    "version": _iv(client, w, b)["version"],
                    "option": "reschedule",
                    "starts_at": at(w.day2, 11).isoformat(),
                    "assignments": [{"skill_id": w.sid("bi"), "assessor_id": w.uid("djamel")}],
                },
            ],
            "approval": approval,
            "messages": msgs,
        },
        headers=w.h["ie"] | {"X-AI-Assisted": "true", "Idempotency-Key": "act_group_1"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["emails_queued"] == 1
    assert len(mail.outbox) == 1  # approved email replaced server template
    assert mail.outbox[0]["subject"] == "Updated schedule for your interviews"
    assert mail.outbox[0]["body"].count("/entretien/confirmer/") == 2
    assert mail.outbox[0]["body"].count("/entretien/reporter/") == 2
    assert db.scalar(select(func.count()).select_from(CandidateMessage)) == 1


def test_tampered_content_wrong_approver_and_bad_placeholders_rejected(
    client,
    w,  # noqa: F811
    mail,
    make_user,
    auth,
):
    from app.models import Role

    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    cand_id = _iv(client, w, iv)["candidate"]["id"]
    mail.outbox.clear()

    msgs = [
        {
            "candidate_id": cand_id,
            "interview_ids": [iv["id"]],
            "kind": "clarification",
            "subject": "Original subject",
            "body": "Hello",
        }
    ]
    approval = _approval("act_bad_1", w.evaluator.public_id, msgs)

    # 1. Edited body after approval -> 422 content_hash_mismatch
    tampered = [msgs[0] | {"body": "Tampered body"}]
    r = client.post(
        "/evaluation/candidate-messages",
        json={"approval": approval, "messages": tampered},
        headers=w.h["ie"] | {"Idempotency-Key": "act_bad_1"},
    )
    assert r.status_code == 422 and r.json()["code"] == "content_hash_mismatch"

    # 2. Mismatched approved_by -> 403 approver_mismatch
    wrong_approver = approval | {"approved_by": w.assessors["amel"].public_id}
    r = client.post(
        "/evaluation/candidate-messages",
        json={"approval": wrong_approver, "messages": msgs},
        headers=w.h["ie"] | {"Idempotency-Key": "act_bad_1"},
    )
    assert r.status_code == 403 and r.json()["code"] == "approver_mismatch"

    # 3. Foreign interview placeholder -> 422
    bad_placeholder = [msgs[0] | {"body": "Link: {{confirm_url:int_other99999999999999999}}"}]
    bad_approval = _approval("act_bad_2", w.evaluator.public_id, bad_placeholder)
    r = client.post(
        "/evaluation/candidate-messages",
        json={"approval": bad_approval, "messages": bad_placeholder},
        headers=w.h["ie"] | {"Idempotency-Key": "act_bad_2"},
    )
    assert r.status_code == 422
    assert mail.outbox == []

    # 4. Duplicate recipient in the same batch -> 422 duplicate_candidate_message
    dup_msgs = [msgs[0], msgs[0]]
    dup_approval = _approval("act_bad_3", w.evaluator.public_id, dup_msgs)
    r = client.post(
        "/evaluation/candidate-messages",
        json={"approval": dup_approval, "messages": dup_msgs},
        headers=w.h["ie"] | {"Idempotency-Key": "act_bad_3"},
    )
    assert r.status_code == 422

    # 5. Unauthorized roles (assessor / HR / recruiter) cannot send approved candidate emails
    for headers in (w.h["amel"], auth(make_user(Role.HR)), auth(make_user(Role.RECRUITER))):
        r = client.post(
            "/evaluation/candidate-messages",
            json={"approval": approval, "messages": msgs},
            headers=headers | {"Idempotency-Key": "act_bad_4"},
        )
        assert r.status_code == 403


def test_clarification_message_failure_and_independent_retry(client, w, mail, db):  # noqa: F811
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    cand_id = _iv(client, w, iv)["candidate"]["id"]
    mail.outbox.clear()

    msgs = [
        {
            "candidate_id": cand_id,
            "interview_ids": [iv["id"]],
            "kind": "availability_request",
            "subject": "Vos disponibilités",
            "body": "Pouvez-vous partager d'autres créneaux ?",
        }
    ]
    approval = _approval("act_avail_1", w.evaluator.public_id, msgs)
    mail.fail = True
    r = client.post(
        "/evaluation/candidate-messages",
        json={"approval": approval, "messages": msgs},
        headers=w.h["ie"] | {"X-AI-Assisted": "true", "Idempotency-Key": "act_avail_1"},
    )
    assert r.status_code == 201, r.text
    msg_id = r.json()[0]["id"]
    fetched = client.get(f"/evaluation/candidate-messages/{msg_id}", headers=w.h["ie"]).json()
    assert fetched["status"] == "failed" and fetched["attempts"] == 1

    # Retry succeeds independently without touching the interview
    mail.fail = False
    retry = client.post(
        f"/evaluation/candidate-messages/{msg_id}/retry",
        json={},
        headers=w.h["ie"] | {"Idempotency-Key": "retry_avail_1"},
    )
    assert retry.status_code == 200, retry.text
    fetched2 = client.get(f"/evaluation/candidate-messages/{msg_id}", headers=w.h["ie"]).json()
    assert fetched2["status"] == "sent" and fetched2["attempts"] == 2
    assert len(mail.outbox) == 1


def test_unknown_outcome_requires_explicit_confirmation_before_resend(
    client,
    w,  # noqa: F811
    mail,
):
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    cand_id = _iv(client, w, iv)["candidate"]["id"]
    mail.outbox.clear()

    msgs = [
        {
            "candidate_id": cand_id,
            "interview_ids": [iv["id"]],
            "kind": "clarification",
            "subject": "Précision entretien",
            "body": "Merci de confirmer votre présence.",
        }
    ]
    approval = _approval("act_unk_1", w.evaluator.public_id, msgs)
    mail.unknown = True
    r = client.post(
        "/evaluation/candidate-messages",
        json={"approval": approval, "messages": msgs},
        headers=w.h["ie"] | {"Idempotency-Key": "act_unk_1"},
    )
    assert r.status_code == 201
    msg_id = r.json()[0]["id"]
    assert (
        client.get(f"/evaluation/candidate-messages/{msg_id}", headers=w.h["ie"]).json()["status"]
        == "unknown"
    )

    # Refused without explicit human confirmation
    mail.unknown = False
    refused = client.post(
        f"/evaluation/candidate-messages/{msg_id}/retry",
        json={"confirm_unknown_resend": False},
        headers=w.h["ie"],
    )
    assert refused.status_code == 409
    assert refused.json()["code"] == "unknown_outcome_requires_confirmation"
    assert len(mail.outbox) == 1  # the original uncertain attempt only

    # Allowed once the human confirms it did not arrive
    ok = client.post(
        f"/evaluation/candidate-messages/{msg_id}/retry",
        json={"confirm_unknown_resend": True},
        headers=w.h["ie"],
    )
    assert ok.status_code == 200
    assert (
        client.get(f"/evaluation/candidate-messages/{msg_id}", headers=w.h["ie"]).json()["status"]
        == "sent"
    )
    assert len(mail.outbox) == 2


def test_server_fallback_reschedule_email_uses_english_when_cv_is_english(
    client,
    w,  # noqa: F811
    mail,
    db,
):
    _attach_cv_language(db, w.apps[0].id, "en")
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    _withdraw(client, w, iv, "amel")
    mail.outbox.clear()
    r = client.post(
        "/evaluation/replanning/apply",
        json={
            "changes": [
                {
                    "interview_id": iv["id"],
                    "version": _iv(client, w, iv)["version"],
                    "option": "reschedule",
                    "starts_at": at(w.day2, 9).isoformat(),
                    "assignments": [{"skill_id": w.sid("archi"), "assessor_id": w.uid("brahim")}],
                }
            ]
        },
        headers=w.h["ie"],
    )
    assert r.status_code == 200, r.text
    assert "new time for your interview" in mail.outbox[0]["subject"]
    assert "Confirm my slot:" in mail.outbox[0]["body"]
    assert "Request another time:" in mail.outbox[0]["body"]
    # Make sure the token still validates cleanly
    assert links.verify(token_from(mail.outbox[0]["body"]))["purpose"] == "confirm"
