"""Stage 5 (applications, documents) and stage 6 (preselection, manager opinions)."""

from sqlalchemy import select

from app.models import AuditLog, Notification, Role
from tests.pipeline import (
    PNG,
    app_state,
    applied,
    apply,
    decide,
    make_pdf,
    stage_action,
)

# ---------------- public postings and the application form ----------------


def test_open_postings_lists_only_stage_5(client, pipe):
    r = client.get("/public/postings")
    assert r.status_code == 200
    assert [p["id"] for p in r.json()["items"]] == [pipe.posting_id]
    assert client.get(f"/public/postings/{pipe.posting_id}").json()["required_documents"] == [
        "cv",
        "cover_letter",
    ]


def test_public_application_stores_files_and_acknowledges(client, pipe, mail, db):
    r = apply(client, pipe.posting_id)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "received"
    assert sorted(body["documents_received"]) == ["cover_letter", "cv"]
    assert any("Candidature reçue" in m["subject"] for m in mail.outbox)
    detail = app_state(client, pipe, body["reference"])
    assert detail["source"] == "public_form"
    assert {d["doc_type"] for d in detail["documents"]} == {"cv", "cover_letter"}
    # the recruiter is told
    kinds = db.scalars(
        select(Notification.kind).where(Notification.user_id == pipe.recruiter.id)
    ).all()
    assert "application_received" in kinds


def test_application_needs_consent_and_required_documents(client, pipe):
    assert apply(client, pipe.posting_id, consent="false").status_code == 422
    r = client.post(
        f"/public/postings/{pipe.posting_id}/applications",
        data={"full_name": "A B", "email": "ab@example.org", "consent": "true"},
        files=[("cv", ("cv.pdf", make_pdf("cv"), "application/pdf"))],
    )
    assert r.status_code == 422
    assert r.json()["details"] == [{"path": "documents.cover_letter", "code": "missing"}]


def test_file_type_is_checked_by_content(client, pipe):
    r = apply(client, pipe.posting_id, cv=b"MZ\x90\x00 not a pdf at all")
    assert r.status_code == 415
    r = apply(client, pipe.posting_id, 2, cv=PNG)  # an image is not a CV
    assert r.status_code == 415


def test_same_candidate_cannot_apply_twice(client, pipe):
    applied(client, pipe, 1)
    assert apply(client, pipe.posting_id, 1).status_code == 409


def test_posting_closed_after_preselection_starts(client, pipe):
    applied(client, pipe, 1)
    assert stage_action(client, pipe, "preselection/start").status_code == 200
    assert apply(client, pipe.posting_id, 2).status_code == 404
    assert client.get("/public/postings").json()["items"] == []


def test_invalid_email_rejected(client, pipe):
    assert apply(client, pipe.posting_id, email="not-an-email").status_code == 422


# ---------------- recruiter: listing, reading, sorting, documents ----------------


def test_recruiter_registers_application_from_another_channel(client, pipe):
    r = client.post(
        f"/requests/{pipe.rid}/applications",
        json={"full_name": "Salon Candidate", "email": "salon@example.org", "channel": "Salon"},
        headers=pipe.h["recruiter"],
    )
    assert r.status_code == 201, r.text
    assert r.json()["source"] == "recruiter"
    assert r.json()["channel"] == "Salon"


def test_list_classify_and_scope(client, pipe, make_user, auth):
    a1 = applied(client, pipe, 1)
    applied(client, pipe, 2)
    r = client.get(f"/requests/{pipe.rid}/applications", headers=pipe.h["recruiter"])
    assert r.status_code == 200
    assert r.json()["total"] == 2
    assert r.json()["counts"] == {"received": 2}
    v = app_state(client, pipe, a1)["version"]
    r = client.patch(
        f"/applications/{a1}/classification",
        json={"version": v, "classification": "priority", "note": "Très bon profil"},
        headers=pipe.h["recruiter"],
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "screening"
    assert r.json()["classification"] == "priority"
    r = client.get(
        f"/requests/{pipe.rid}/applications?classification=priority", headers=pipe.h["recruiter"]
    )
    assert [i["id"] for i in r.json()["items"]] == [a1]
    # manager (owner) and HR read; another recruiter or manager gets 404; assessor 403
    assert client.get(f"/applications/{a1}", headers=pipe.h["manager"]).status_code == 200
    assert client.get(f"/applications/{a1}", headers=pipe.h["hr"]).status_code == 200
    other_rec = auth(make_user(Role.RECRUITER))
    assert client.get(f"/applications/{a1}", headers=other_rec).status_code == 404
    other_mgr = auth(make_user(Role.MANAGER))
    assert client.get(f"/applications/{a1}", headers=other_mgr).status_code == 404
    assessor = auth(make_user(Role.ASSESSOR))
    assert client.get(f"/applications/{a1}", headers=assessor).status_code == 403
    # only the recruiter classifies
    r = client.patch(
        f"/applications/{a1}/classification",
        json={"version": 1, "classification": "possible"},
        headers=pipe.h["hr"],
    )
    assert r.status_code == 403


def test_download_and_upload_documents(client, pipe, db):
    a1 = applied(client, pipe, 1)
    docs = app_state(client, pipe, a1)["documents"]
    cv = next(d for d in docs if d["doc_type"] == "cv")
    r = client.get(f"/applications/{a1}/documents/{cv['id']}/content", headers=pipe.h["manager"])
    assert r.status_code == 200
    assert r.content.startswith(b"%PDF-")
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith("attachment")
    assert (
        db.scalar(select(AuditLog.id).where(AuditLog.action == "document_downloaded")) is not None
    )
    # a document of another application is not reachable through this one
    a2 = applied(client, pipe, 2)
    r = client.get(f"/applications/{a2}/documents/{cv['id']}/content", headers=pipe.h["hr"])
    assert r.status_code == 404
    # the recruiter adds a diploma (image)
    r = client.post(
        f"/applications/{a1}/documents",
        data={"doc_type": "diploma"},
        files={"file": ("../../etc/diplome.png", PNG, "image/png")},
        headers=pipe.h["recruiter"],
    )
    assert r.status_code == 201, r.text
    assert r.json()["original_filename"] == "diplome.png"
    assert r.json()["content_type"] == "image/png"


def test_withdrawal(client, pipe):
    a1 = applied(client, pipe, 1)
    r = client.post(
        f"/applications/{a1}/withdraw",
        json={
            "version": app_state(client, pipe, a1)["version"],
            "reason": "Le candidat a accepté une autre offre",
        },
        headers=pipe.h["recruiter"],
    )
    assert r.status_code == 200
    assert r.json()["status"] == "withdrawn"


# ---------------- stage 6: preselection ----------------


def test_preselection_needs_applications_and_decisions(client, pipe, db):
    assert stage_action(client, pipe, "preselection/start").status_code == 409  # none received
    a1, a2 = applied(client, pipe, 1), applied(client, pipe, 2)
    # decisions are refused before stage 6
    assert decide(client, pipe, a1, "shortlist").status_code == 409
    r = stage_action(client, pipe, "preselection/start")
    assert r.status_code == 200 and r.json()["stage"] == 6
    assert decide(client, pipe, a1, "shortlist").status_code == 200
    r = stage_action(client, pipe, "preselection/complete")
    assert r.status_code == 409 and r.json()["code"] == "undecided_applications"
    # justification is mandatory and must say something
    v = app_state(client, pipe, a2)["version"]
    for why in ("", "   ", "trop"):
        r = client.post(
            f"/applications/{a2}/reject",
            json={"version": v, "justification": why},
            headers=pipe.h["recruiter"],
        )
        assert r.status_code == 422
    r = decide(client, pipe, a2, "reject", "Expérience SQL insuffisante pour le poste")
    assert r.status_code == 200
    assert r.json()["decision_reason"] == "Expérience SQL insuffisante pour le poste"
    r = stage_action(client, pipe, "preselection/complete")
    assert r.status_code == 200 and r.json()["stage"] == 7
    # evaluator and manager are told the shortlist is ready
    told = set(
        db.scalars(select(Notification.user_id).where(Notification.kind == "shortlist_ready"))
    )
    assert told == {pipe.evaluator.id, pipe.manager.id}
    # decisions are frozen after stage 6
    assert decide(client, pipe, a2, "reopen").status_code == 409


def test_reopen_and_empty_shortlist(client, pipe):
    a1 = applied(client, pipe, 1)
    stage_action(client, pipe, "preselection/start")
    assert decide(client, pipe, a1, "reject", "Ne correspond pas au profil").status_code == 200
    r = stage_action(client, pipe, "preselection/complete")
    assert r.status_code == 409 and r.json()["code"] == "empty_shortlist"
    r = decide(client, pipe, a1, "reopen", "Nouvel examen demandé par le manager")
    assert r.status_code == 200
    assert r.json()["status"] == "screening"
    assert r.json()["decision_reason"] is None


def test_only_recruiter_moves_preselection(client, pipe):
    applied(client, pipe, 1)
    assert stage_action(client, pipe, "preselection/start", who="hr").status_code == 403
    assert stage_action(client, pipe, "preselection/start", who="manager").status_code == 403


# ---------------- stage 6: manager opinions ----------------


def test_manager_opinion_cycle(client, pipe, make_user, auth, db):
    a1 = applied(client, pipe, 1)
    r = client.post(
        f"/applications/{a1}/opinions",
        json={"question": "Ce profil vous convient-il pour l'équipe BI ?"},
        headers=pipe.h["recruiter"],
    )
    assert r.status_code == 201, r.text
    op = r.json()
    assert op["status"] == "requested"
    # one pending request at a time
    r = client.post(
        f"/applications/{a1}/opinions", json={"question": "Encore ?"}, headers=pipe.h["recruiter"]
    )
    assert r.status_code == 409
    mine = client.get("/opinions?status=requested", headers=pipe.h["manager"]).json()
    assert [o["id"] for o in mine] == [op["id"]]
    other_mgr = auth(make_user(Role.MANAGER))
    assert client.get("/opinions", headers=other_mgr).json() == []
    r = client.post(
        f"/opinions/{op['id']}/answer",
        json={"opinion": "favorable", "comment": "Oui, à rencontrer"},
        headers=other_mgr,
    )
    assert r.status_code == 404
    r = client.post(
        f"/opinions/{op['id']}/answer", json={"opinion": "favorable"}, headers=pipe.h["recruiter"]
    )
    assert r.status_code == 403
    r = client.post(
        f"/opinions/{op['id']}/answer",
        json={"opinion": "favorable", "comment": "Oui, à rencontrer"},
        headers=pipe.h["manager"],
    )
    assert r.status_code == 200
    assert r.json()["opinion"] == "favorable"
    r = client.post(
        f"/opinions/{op['id']}/answer", json={"opinion": "reserved"}, headers=pipe.h["manager"]
    )
    assert r.status_code == 409
    assert app_state(client, pipe, a1)["opinions"][0]["comment"] == "Oui, à rencontrer"
    kinds = set(db.scalars(select(Notification.kind)))
    assert {"opinion_requested", "opinion_given"} <= kinds
