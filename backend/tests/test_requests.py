import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.models import AuditLog, EmailLog, Role, StatusHistory
from tests.helpers import (
    approve,
    approved_request,
    create_request,
    full_request,
    submit,
    submitted_request,
)


@pytest.fixture
def manager(make_user):
    return make_user(Role.MANAGER)


@pytest.fixture
def hr(make_user):
    return make_user(Role.HR)


# ---------------- create / validate / edit ----------------


def test_manager_creates_incomplete_draft(client, manager, auth):
    r = client.post("/requests", json={}, headers=auth(manager))
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "draft" and body["stage"] == 1 and body["version"] == 1
    assert body["id"].startswith("req_") and body["manager"]["id"] == manager.public_id
    assert body["title"] is None and body["positions"] == [] and body["skills"] == []


def test_full_draft_roundtrip(client, manager, auth):
    r = create_request(client, auth(manager))
    assert [p["count"] for p in r["positions"]] == [2, 1]
    assert {s["name"] for s in r["skills"]} == {"SQL", "Power BI"}
    assert r["start_date"] == "2027-03-01"


def test_update_keeps_skills_with_the_same_name(client, manager, auth):
    """Re-sending a skill under the same name (changed category or case) updates it: no conflict."""
    h = auth(manager)
    r = create_request(client, h)
    skills = [
        {"name": "sql", "category": "learnable"},
        {"name": "Power BI", "category": "must"},
        {"name": "Python", "category": "nice"},
    ]
    r = client.patch(f"/requests/{r['id']}", json={"version": r["version"], "skills": skills}, headers=h)
    assert r.status_code == 200, r.text
    got = {s["name"]: s["category"] for s in r.json()["skills"]}
    assert got == {"sql": "learnable", "Power BI": "must", "Python": "nice"}
    body = r.json()
    r = client.patch(
        f"/requests/{body['id']}",
        json={"version": body["version"], "skills": [{"name": "Python", "category": "must"}]},
        headers=h,
    )
    assert r.status_code == 200 and [s["name"] for s in r.json()["skills"]] == ["Python"]


def test_profile_fields_roundtrip_and_versions(client, manager, hr, auth):
    """Department, experience and additional information are optional, editable and kept per version."""
    h = auth(manager)
    body = full_request(department="Data", experience="3 ans en BI", additional_info="Teletravail partiel")
    r = client.post("/requests", json=body, headers=h).json()
    assert (r["department"], r["experience"], r["additional_info"]) == (
        "Data",
        "3 ans en BI",
        "Teletravail partiel",
    )
    r = client.patch(
        f"/requests/{r['id']}", json={"version": r["version"], "experience": "  "}, headers=h
    ).json()
    assert r["experience"] is None and r["department"] == "Data"  # blank clears, others kept
    r = client.post(f"/requests/{r['id']}/submit", json={"version": r["version"]}, headers=h)
    assert r.status_code == 200
    versions = client.get(f"/requests/{r.json()['id']}/versions", headers=auth(hr)).json()
    assert versions[-1]["snapshot"]["department"] == "Data"
    assert versions[-1]["snapshot"]["additional_info"] == "Teletravail partiel"


@pytest.mark.parametrize("role", [Role.HR, Role.RECRUITER, Role.INTERNAL_EVALUATOR, Role.ASSESSOR])
def test_only_manager_creates_requests(client, make_user, auth, role):
    assert client.post("/requests", json={}, headers=auth(make_user(role))).status_code == 403


def test_create_requires_authentication(client):
    assert client.post("/requests", json={}).status_code == 401


@pytest.mark.parametrize(
    "payload",
    [
        {"title": 5},
        {"unknown": 1},
        {"start_date": "not-a-date"},
        {"start_date": "2027-13-45"},
        {"positions": [{"location": "Alger", "count": 0}]},
        {"positions": [{"location": "Alger", "count": "two"}]},
        {"positions": [{"location": "Alger", "count": 1, "extra": 1}]},
        {"skills": [{"name": "SQL", "category": "essential"}]},
        {"skills": [{"name": "SQL", "category": "must", "years": -1}]},
        {"skills": [{"name": "SQL", "category": "must"}, {"name": " sql ", "category": "nice"}]},
        {
            "skills": [
                {"name": "Éléctricité", "category": "must"},
                {"name": "electricite", "category": "must"},
            ]
        },
        {"languages": "français"},
        {"title": "x" * 201},
    ],
)
def test_invalid_payloads_422(client, manager, auth, payload):
    r = client.post("/requests", json=payload, headers=auth(manager))
    assert r.status_code == 422 and r.json()["code"] == "validation_error"


def test_update_replaces_lists_and_bumps_version(client, manager, auth):
    h = auth(manager)
    req = create_request(client, h)
    r = client.patch(
        f"/requests/{req['id']}",
        json={
            "version": req["version"],
            "title": "Senior analyst",
            "positions": [{"location": "Annaba", "count": 3}],
            "skills": [],
        },
        headers=h,
    )
    assert r.status_code == 200
    body = r.json()
    assert body["title"] == "Senior analyst" and body["version"] == 2
    assert body["positions"] == [{"location": "Annaba", "count": 3}] and body["skills"] == []
    assert body["reason"] == "new_position"  # untouched fields stay


def test_update_stale_version_409(client, manager, auth):
    h = auth(manager)
    req = create_request(client, h)
    ok = client.patch(f"/requests/{req['id']}", json={"version": 1, "title": "A"}, headers=h)
    stale = client.patch(f"/requests/{req['id']}", json={"version": 1, "title": "B"}, headers=h)
    assert ok.status_code == 200
    assert stale.status_code == 409 and stale.json()["code"] == "stale_version"


def test_update_requires_version_in_body(client, manager, auth):
    h = auth(manager)
    req = create_request(client, h)
    assert client.patch(f"/requests/{req['id']}", json={"title": "A"}, headers=h).status_code == 422


def test_cannot_edit_after_submission(client, manager, auth):
    h = auth(manager)
    req = submitted_request(client, h)
    r = client.patch(
        f"/requests/{req['id']}", json={"version": req["version"], "title": "X"}, headers=h
    )
    assert r.status_code == 409 and r.json()["code"] == "invalid_status"


def test_other_manager_cannot_see_or_edit_404(client, make_user, manager, auth):
    req = create_request(client, auth(manager))
    other = auth(make_user(Role.MANAGER))
    assert client.get(f"/requests/{req['id']}", headers=other).status_code == 404
    r = client.patch(f"/requests/{req['id']}", json={"version": 1, "title": "x"}, headers=other)
    assert r.status_code == 404
    assert (
        client.post(f"/requests/{req['id']}/submit", json={"version": 1}, headers=other).status_code
        == 404
    )
    assert client.get(f"/requests/{req['id']}/versions", headers=other).status_code == 404
    assert client.get(f"/requests/{req['id']}/tracking", headers=other).status_code == 404
    assert client.get(f"/requests/{req['id']}/comments", headers=other).status_code == 404


def test_unknown_request_404(client, manager, auth):
    assert client.get("/requests/req_missing", headers=auth(manager)).status_code == 404


def test_hr_cannot_edit_or_submit_manager_requests(client, manager, hr, auth):
    req = create_request(client, auth(manager))
    h = auth(hr)
    assert client.patch(f"/requests/{req['id']}", json={"version": 1}, headers=h).status_code == 403
    assert (
        client.post(f"/requests/{req['id']}/submit", json={"version": 1}, headers=h).status_code
        == 403
    )


# ---------------- listing and scope ----------------


def test_list_is_scoped_filtered_sorted_paginated(client, make_user, manager, hr, auth):
    mh = auth(manager)
    other_manager = make_user(Role.MANAGER)
    for i in range(3):
        create_request(client, mh, title=f"R{i}")
    create_request(client, auth(other_manager), title="Theirs")
    submitted_request(client, mh, title="Sent")

    mine = client.get("/requests", params={"page_size": 100}, headers=mh).json()
    assert mine["total"] == 4 and all(
        i["manager"]["id"] == manager.public_id for i in mine["items"]
    )
    allr = client.get("/requests", params={"page_size": 100}, headers=auth(hr)).json()
    assert allr["total"] == 5
    drafts = client.get("/requests", params={"status": "draft"}, headers=mh).json()
    assert drafts["total"] == 3
    page = client.get(
        "/requests", params={"page": 2, "page_size": 3, "sort": "title"}, headers=mh
    ).json()
    assert len(page["items"]) == 1 and page["total"] == 4
    titles = [
        i["title"]
        for i in client.get("/requests", params={"sort": "title"}, headers=mh).json()["items"]
    ]
    assert titles == sorted(titles)


@pytest.mark.parametrize(
    "params",
    [{"page": 0}, {"page_size": 101}, {"status": "weird"}, {"stage": 10}, {"sort": "password"}],
)
def test_list_bad_params_422(client, manager, auth, params):
    assert client.get("/requests", params=params, headers=auth(manager)).status_code == 422


def test_assessor_sees_no_requests_and_is_refused(client, make_user, auth):
    assert client.get("/requests", headers=auth(make_user(Role.ASSESSOR))).status_code == 403


# ---------------- submit: incomplete submission ----------------


def test_incomplete_submit_422_lists_missing_and_emails_once(client, manager, auth, mail, db):
    h = auth(manager)
    req = client.post("/requests", json={"title": "Only a title"}, headers=h).json()
    r = submit(client, h, req)
    assert r.status_code == 422
    body = r.json()
    assert body["code"] == "incomplete_submission"
    fields = {d["field"] for d in body["details"]}
    assert fields == {"reason", "start_date", "responsibilities", "positions", "skills"}
    assert all(d["label_fr"] and d["code"] for d in body["details"])
    # status unchanged
    assert client.get(f"/requests/{req['id']}", headers=h).json()["status"] == "draft"
    # one email, to the author, in French, listing what to add
    assert len(mail.outbox) == 1
    msg = mail.outbox[0]
    assert msg["to"] == manager.email and "manquantes" in msg["subject"]
    assert (
        "Date de début souhaitée" in msg["body"]
        and "Au moins une compétence obligatoire" in msg["body"]
    )
    log = db.scalars(select(EmailLog)).all()
    assert len(log) == 1 and log[0].status == "sent" and log[0].missing_hash


def test_identical_missing_list_is_not_emailed_twice(client, manager, auth, mail, db):
    h = auth(manager)
    req = client.post("/requests", json={"title": "T"}, headers=h).json()
    assert submit(client, h, req).status_code == 422
    assert submit(client, h, req).status_code == 422
    assert submit(client, h, req).status_code == 422
    assert len(mail.outbox) == 1
    assert len(db.scalars(select(EmailLog)).all()) == 1


def test_changed_missing_list_is_emailed_again(client, manager, auth, mail):
    h = auth(manager)
    req = client.post("/requests", json={"title": "T"}, headers=h).json()
    submit(client, h, req)
    req = client.patch(
        f"/requests/{req['id']}", json={"version": 1, "reason": "replacement"}, headers=h
    ).json()
    r = submit(client, h, req)
    assert r.status_code == 422
    assert len(mail.outbox) == 2
    assert "Motif du recrutement" in mail.outbox[0]["body"]
    assert "Motif du recrutement" not in mail.outbox[1]["body"]


def test_same_list_in_different_order_is_the_same_list(client, manager, auth, mail):
    h = auth(manager)
    req = client.post("/requests", json={}, headers=h).json()
    submit(client, h, req)
    submit(client, h, req)
    assert len(mail.outbox) == 1


def test_missing_list_dedupe_is_per_object(client, manager, auth, mail):
    h = auth(manager)
    a = client.post("/requests", json={}, headers=h).json()
    b = client.post("/requests", json={}, headers=h).json()
    submit(client, h, a)
    submit(client, h, b)
    assert len(mail.outbox) == 2


def test_smtp_failure_does_not_break_the_response_and_can_be_retried(
    client, manager, auth, mail, db
):
    h = auth(manager)
    req = client.post("/requests", json={}, headers=h).json()
    mail.fail = True
    r = submit(client, h, req)
    assert r.status_code == 422 and r.json()["code"] == "incomplete_submission"
    assert [e.status for e in db.scalars(select(EmailLog)).all()] == ["failed"]
    mail.fail = False
    db.rollback()
    assert submit(client, h, req).status_code == 422
    assert len(mail.outbox) == 1  # a failed attempt does not count as "already sent"
    db.rollback()
    assert [e.status for e in db.scalars(select(EmailLog).order_by(EmailLog.id)).all()] == [
        "failed",
        "sent",
    ]


def test_format_errors_send_no_email(client, manager, auth, mail):
    h = auth(manager)
    assert client.post("/requests", json={"start_date": "garbage"}, headers=h).status_code == 422
    req = client.post("/requests", json={}, headers=h).json()
    assert (
        client.post(f"/requests/{req['id']}/submit", json={"version": "x"}, headers=h).status_code
        == 422
    )
    assert client.post(f"/requests/{req['id']}/submit", json={}, headers=h).status_code == 422
    assert mail.outbox == []


def test_blank_strings_count_as_missing(client, manager, auth, mail):
    h = auth(manager)
    req = create_request(client, h, title="   ", responsibilities="")
    r = submit(client, h, req)
    assert {d["field"] for d in r.json()["details"]} == {"title", "responsibilities"}


def test_must_have_skill_and_position_details_required(client, manager, auth):
    h = auth(manager)
    req = create_request(
        client,
        h,
        skills=[{"name": "SQL", "category": "nice"}],
        positions=[{"location": None, "count": 2}, {"location": "Alger"}],
    )
    fields = {d["field"] for d in submit(client, h, req).json()["details"]}
    assert fields == {"skills", "positions[0].location", "positions[1].count"}


def test_stale_version_on_submit_409_before_validation(client, manager, auth, mail):
    h = auth(manager)
    req = client.post("/requests", json={}, headers=h).json()
    r = client.post(f"/requests/{req['id']}/submit", json={"version": 99}, headers=h)
    assert r.status_code == 409 and mail.outbox == []


def test_complete_submit_goes_to_stage_2_and_snapshots(client, manager, auth, mail):
    h = auth(manager)
    sub = submitted_request(client, h)
    assert sub["status"] == "submitted" and sub["stage"] == 2 and sub["version"] == 2
    assert mail.outbox == []
    versions = client.get(f"/requests/{sub['id']}/versions", headers=h).json()
    assert len(versions) == 1 and versions[0]["version_no"] == 1
    assert versions[0]["snapshot"]["title"] == "Data analyst"
    # cannot submit twice
    again = submit(client, h, sub)
    assert again.status_code == 409 and again.json()["code"] == "invalid_status"


# ---------------- HR review ----------------


def test_hr_approves(client, manager, hr, auth):
    sub = submitted_request(client, auth(manager))
    r = client.post(
        f"/requests/{sub['id']}/review/approve", json={"version": sub["version"]}, headers=auth(hr)
    )
    assert r.status_code == 200
    assert r.json()["status"] == "approved" and r.json()["stage"] == 3


def test_manager_cannot_review_own_request_403(client, manager, auth):
    h = auth(manager)
    sub = submitted_request(client, h)
    for action, body in [
        ("approve", {"version": sub["version"]}),
        ("return", {"version": sub["version"], "comment": "x"}),
        ("reject", {"version": sub["version"], "reason_code": "other", "reason_text": "x"}),
    ]:
        assert (
            client.post(f"/requests/{sub['id']}/review/{action}", json=body, headers=h).status_code
            == 403
        )


def test_review_of_unsubmitted_request_409(client, manager, hr, auth):
    req = create_request(client, auth(manager))
    r = client.post(
        f"/requests/{req['id']}/review/approve", json={"version": req["version"]}, headers=auth(hr)
    )
    assert r.status_code == 409 and r.json()["code"] == "invalid_status"


def test_review_stale_version_409(client, manager, hr, auth):
    sub = submitted_request(client, auth(manager))
    r = client.post(f"/requests/{sub['id']}/review/approve", json={"version": 1}, headers=auth(hr))
    assert r.status_code == 409 and r.json()["code"] == "stale_version"


def test_return_needs_comment_then_loop_back_to_manager(client, manager, hr, auth):
    mh, hh = auth(manager), auth(hr)
    sub = submitted_request(client, mh)
    no_comment = client.post(
        f"/requests/{sub['id']}/review/return", json={"version": sub["version"]}, headers=hh
    )
    assert no_comment.status_code == 422
    blank = client.post(
        f"/requests/{sub['id']}/review/return",
        json={"version": sub["version"], "comment": "   "},
        headers=hh,
    )
    assert blank.status_code == 422

    ret = client.post(
        f"/requests/{sub['id']}/review/return",
        json={"version": sub["version"], "comment": "Precise the tools"},
        headers=hh,
    )
    assert ret.status_code == 200
    returned = ret.json()
    assert returned["status"] == "returned" and returned["stage"] == 1
    assert returned["rejection_code"] is None  # returned is not rejected (R2)

    comments = client.get(f"/requests/{sub['id']}/comments", headers=mh).json()
    assert [(c["kind"], c["body"], c["author_role"]) for c in comments] == [
        ("return", "Precise the tools", "hr")
    ]

    # manager corrects and resubmits; old version stays visible
    edited = client.patch(
        f"/requests/{sub['id']}",
        json={"version": returned["version"], "title": "Data analyst II"},
        headers=mh,
    ).json()
    again = submit(client, mh, edited)
    assert again.status_code == 200 and again.json()["status"] == "submitted"
    versions = client.get(f"/requests/{sub['id']}/versions", headers=mh).json()
    assert [v["version_no"] for v in versions] == [1, 2]
    assert versions[0]["snapshot"]["title"] == "Data analyst"
    assert versions[1]["snapshot"]["title"] == "Data analyst II"
    # HR can read the same history, then approve
    assert len(client.get(f"/requests/{sub['id']}/versions", headers=hh).json()) == 2
    assert approve(client, hh, again.json())["status"] == "approved"


def test_reject_requires_code_and_text_and_is_final(client, manager, hr, auth):
    mh, hh = auth(manager), auth(hr)
    sub = submitted_request(client, mh)
    base = f"/requests/{sub['id']}/review/reject"
    for bad in (
        {"version": sub["version"]},
        {"version": sub["version"], "reason_code": "other"},
        {"version": sub["version"], "reason_text": "no"},
        {"version": sub["version"], "reason_code": "because", "reason_text": "no"},
        {"version": sub["version"], "reason_code": "other", "reason_text": " "},
    ):
        assert client.post(base, json=bad, headers=hh).status_code == 422
    r = client.post(
        base,
        json={
            "version": sub["version"],
            "reason_code": "budget",
            "reason_text": "No budget this year",
        },
        headers=hh,
    )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "rejected" and body["rejection_code"] == "budget"
    assert body["rejection_text"] == "No budget this year"
    # final: cannot be approved or edited or resubmitted
    assert (
        client.post(
            f"/requests/{sub['id']}/review/approve", json={"version": body["version"]}, headers=hh
        ).status_code
        == 409
    )
    assert (
        client.patch(
            f"/requests/{sub['id']}", json={"version": body["version"], "title": "x"}, headers=mh
        ).status_code
        == 409
    )
    assert submit(client, mh, body).status_code == 409


def test_database_refuses_rejected_without_reason(client, manager, auth, db):
    req = create_request(client, auth(manager))
    with pytest.raises(IntegrityError):
        db.execute(
            text("UPDATE recruitment_requests SET status='rejected' WHERE public_id = :p"),
            {"p": req["id"]},
        )
    db.rollback()


def test_status_history_records_author_and_date(client, manager, hr, auth, db):
    mh, hh = auth(manager), auth(hr)
    sub = submitted_request(client, mh)
    approve(client, hh, sub)
    rows = db.scalars(
        select(StatusHistory)
        .where(StatusHistory.entity_type == "request")
        .order_by(StatusHistory.id)
    ).all()
    assert [(r.from_status, r.to_status) for r in rows] == [
        (None, "draft"),
        ("draft", "submitted"),
        ("submitted", "approved"),
    ]
    assert [r.actor_id for r in rows] == [manager.id, manager.id, hr.id]
    assert all(r.at for r in rows)


def test_audit_entries_for_request_lifecycle(client, manager, hr, auth, db):
    mh = auth(manager)
    sub = submitted_request(client, mh)
    approve(client, auth(hr), sub)
    actions = [
        a.action
        for a in db.scalars(
            select(AuditLog).where(AuditLog.entity_type == "request").order_by(AuditLog.id)
        )
    ]
    assert actions == ["request_created", "request_submit", "request_approve"]


def test_tracking_checklist_and_who_must_act(client, manager, hr, auth):
    mh, hh = auth(manager), auth(hr)
    req = create_request(client, mh)
    t = client.get(f"/requests/{req['id']}/tracking", headers=mh).json()
    assert t["waiting_on"] == "manager" and t["stage"] == 1
    assert [s["state"] for s in t["checklist"]][:2] == ["current", "pending"]
    sub = submit(client, mh, req).json()
    t = client.get(f"/requests/{req['id']}/tracking", headers=mh).json()
    assert t["waiting_on"] == "hr" and t["checklist"][0]["state"] == "done"
    assert t["checklist"][1]["state"] == "current"
    approve(client, hh, sub)
    t = client.get(f"/requests/{req['id']}/tracking", headers=mh).json()
    assert t["waiting_on"] == "recruiter" and t["stage"] == 3
    assert [h["to_status"] for h in t["history"]] == ["draft", "submitted", "approved"]
    assert t["checklist"][1]["state"] == "done" and t["checklist"][2]["state"] == "current"
    assert len(t["checklist"]) == 9 and all(s["label_fr"] for s in t["checklist"])


def test_tracking_after_rejection(client, manager, hr, auth):
    mh = auth(manager)
    sub = submitted_request(client, mh)
    client.post(
        f"/requests/{sub['id']}/review/reject",
        json={"version": sub["version"], "reason_code": "duplicate", "reason_text": "dup"},
        headers=auth(hr),
    )
    t = client.get(f"/requests/{sub['id']}/tracking", headers=mh).json()
    assert t["waiting_on"] is None and t["checklist"][1]["state"] == "rejected"


# ---------------- comments ----------------


def test_comments_between_manager_and_hr(client, make_user, manager, hr, auth):
    mh, hh = auth(manager), auth(hr)
    req = create_request(client, mh)
    assert (
        client.post(
            f"/requests/{req['id']}/comments", json={"body": "Question for HR"}, headers=mh
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/requests/{req['id']}/comments", json={"body": "Answer"}, headers=hh
        ).status_code
        == 201
    )
    got = client.get(f"/requests/{req['id']}/comments", headers=mh).json()
    assert [(c["author_role"], c["body"]) for c in got] == [
        ("manager", "Question for HR"),
        ("hr", "Answer"),
    ]
    assert got[0]["id"].startswith("cmt_")
    assert (
        client.post(f"/requests/{req['id']}/comments", json={"body": " "}, headers=mh).status_code
        == 422
    )
    rec = auth(make_user(Role.RECRUITER))
    assert (
        client.post(f"/requests/{req['id']}/comments", json={"body": "x"}, headers=rec).status_code
        == 403
    )
    other = auth(make_user(Role.MANAGER))
    assert (
        client.post(
            f"/requests/{req['id']}/comments", json={"body": "x"}, headers=other
        ).status_code
        == 404
    )


# ---------------- workflow engine ----------------


def test_transition_table_has_no_duplicate_rows_and_known_roles():
    from app.services.workflow.engine import TABLE

    keys = [(t.entity, t.from_status, t.action) for t in TABLE]
    assert len(keys) == len(set(keys))
    assert all(t.roles for t in TABLE)


def test_status_is_only_assigned_by_the_workflow_engine():
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "app"
    offenders = []
    for path in root.rglob("*.py"):
        if path.name == "engine.py":
            continue
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"\.(status|stage)\s*=[^=]", line):
                offenders.append(f"{path.relative_to(root)}:{n}")
    assert offenders == []


def test_events_hook_called_after_commit(client, manager, hr, auth, monkeypatch):
    seen = []
    monkeypatch.setattr("app.services.workflow.engine.on_status_changed", seen.append)
    sub = submitted_request(client, auth(manager))
    assert [(e.entity_type, e.old_status, e.new_status) for e in seen] == [
        ("request", "draft", "submitted")
    ]
    assert (
        seen[0].public_id == sub["id"] and seen[0].actor == manager.public_id and seen[0].timestamp
    )


def test_hook_not_called_when_request_fails(client, manager, auth, monkeypatch):
    seen = []
    monkeypatch.setattr("app.services.workflow.engine.on_status_changed", seen.append)
    req = client.post("/requests", json={}, headers=auth(manager)).json()
    assert submit(client, auth(manager), req).status_code == 422
    assert seen == []


def test_full_request_payload_helper_is_valid():
    assert full_request()["positions"][0]["count"] == 2
    assert approved_request  # imported for later phases
