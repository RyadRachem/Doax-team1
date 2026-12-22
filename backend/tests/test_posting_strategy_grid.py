import pytest
from sqlalchemy import select

from app.core.database import new_session
from app.models import EmailLog, RecruitmentRequest, Role, StatusHistory
from app.modules.gestion_manager.grid import lock_grid
from tests.helpers import (
    GRID,
    POSTING_COMPLETE,
    approved_posting,
    approved_request,
    approved_strategy,
    assign,
    create_posting,
    submitted_request,
)


@pytest.fixture
def w(client, make_user, auth):
    manager, hr = make_user(Role.MANAGER), make_user(Role.HR)
    recruiter = make_user(Role.RECRUITER)
    h = {"m": auth(manager), "h": auth(hr), "r": auth(recruiter)}
    req = approved_request(client, h["m"], h["h"])
    assert assign(client, h["h"], recruiter, req, "recruiter").status_code == 201
    return {"manager": manager, "hr": hr, "recruiter": recruiter, "h": h, "req": req}


def url(w, suffix=""):
    return f"/requests/{w['req']['id']}{suffix}"


def stage_of(w) -> int:
    db = new_session()
    try:
        return db.scalar(
            select(RecruitmentRequest.stage).where(RecruitmentRequest.public_id == w["req"]["id"])
        )
    finally:
        db.close()


# ---------------- posting ----------------


def test_posting_is_prefilled_from_the_request(client, w):
    p = create_posting(client, w["h"]["r"], w["req"])
    assert p["status"] == "draft" and p["id"].startswith("post_")
    assert p["title"] == "Data analyst"
    assert p["work_location"] == "Alger, Oran"
    assert "SQL" in p["qualifications"] and "Power BI" not in p["qualifications"]
    assert p["required_documents"] == ["cv"] and p["employment_terms"] is None


def test_posting_create_rules(client, w, make_user, auth):
    rh = w["h"]["r"]
    create_posting(client, rh, w["req"])
    dup = client.post(url(w, "/posting"), headers=rh)
    assert dup.status_code == 409 and dup.json()["code"] == "already_exists"
    assert client.post(url(w, "/posting"), headers=w["h"]["h"]).status_code == 403
    assert client.post(url(w, "/posting"), headers=w["h"]["m"]).status_code == 403
    stranger = auth(make_user(Role.RECRUITER))
    assert client.post(url(w, "/posting"), headers=stranger).status_code == 404
    assert client.get(url(w, "/posting"), headers=stranger).status_code == 404


def test_posting_on_unapproved_request_is_invisible(client, w):
    sub = submitted_request(client, w["h"]["m"], title="Pending")
    assert client.post(f"/requests/{sub['id']}/posting", headers=w["h"]["r"]).status_code == 404


def test_posting_not_created_yet_404(client, w):
    assert client.get(url(w, "/posting"), headers=w["h"]["r"]).status_code == 404


def test_posting_edit_validation_and_versioning(client, w):
    rh = w["h"]["r"]
    p = create_posting(client, rh, w["req"])
    for bad in (
        {"version": p["version"], "required_documents": ["passport"]},
        {"version": p["version"], "required_documents": ["cv", "cv"]},
        {"version": p["version"], "title": 3},
        {"version": p["version"], "salary": 1},
        {"title": "no version"},
    ):
        assert client.patch(url(w, "/posting"), json=bad, headers=rh).status_code == 422
    ok = client.patch(
        url(w, "/posting"), json={"version": p["version"], "title": "Analyste"}, headers=rh
    )
    assert ok.status_code == 200 and ok.json()["version"] == p["version"] + 1
    stale = client.patch(
        url(w, "/posting"), json={"version": p["version"], "title": "X"}, headers=rh
    )
    assert stale.status_code == 409


def test_posting_incomplete_submit_emails_the_recruiter_once(client, w, mail, db):
    rh = w["h"]["r"]
    p = create_posting(client, rh, w["req"])
    p = client.patch(
        url(w, "/posting"), json={"version": p["version"], "work_location": ""}, headers=rh
    ).json()
    for _ in range(2):
        r = client.post(url(w, "/posting/submit"), json={"version": p["version"]}, headers=rh)
        assert r.status_code == 422 and r.json()["code"] == "incomplete_submission"
        assert {d["field"] for d in r.json()["details"]} == {"work_location", "employment_terms"}
    assert len(mail.outbox) == 1 and mail.outbox[0]["to"] == w["recruiter"].email
    assert "Lieu de travail" in mail.outbox[0]["body"]
    assert db.scalar(select(EmailLog.object_ref)) == p["id"]


def test_posting_review_loop_and_stage_advance(client, w, db):
    rh, hh = w["h"]["r"], w["h"]["h"]
    p = create_posting(client, rh, w["req"])
    p = client.patch(
        url(w, "/posting"), json={"version": p["version"], **POSTING_COMPLETE}, headers=rh
    ).json()
    p = client.post(url(w, "/posting/submit"), json={"version": p["version"]}, headers=rh).json()
    assert p["status"] == "submitted"
    # cannot edit while submitted; recruiter cannot approve
    assert (
        client.patch(
            url(w, "/posting"), json={"version": p["version"], "title": "x"}, headers=rh
        ).status_code
        == 409
    )
    assert (
        client.post(
            url(w, "/posting/approve"), json={"version": p["version"]}, headers=rh
        ).status_code
        == 403
    )
    # return needs a comment
    assert (
        client.post(
            url(w, "/posting/return"), json={"version": p["version"]}, headers=hh
        ).status_code
        == 422
    )
    p = client.post(
        url(w, "/posting/return"),
        json={"version": p["version"], "comment": "Préciser le salaire"},
        headers=hh,
    ).json()
    assert p["status"] == "returned" and p["review_comment"] == "Préciser le salaire"
    assert stage_of(w) == 3
    p = client.patch(
        url(w, "/posting"),
        json={"version": p["version"], "employment_terms": "CDI 120k DA"},
        headers=rh,
    ).json()
    p = client.post(url(w, "/posting/submit"), json={"version": p["version"]}, headers=rh).json()
    versions = client.get(url(w, "/posting/versions"), headers=hh).json()
    assert [v["version_no"] for v in versions] == [1, 2]
    assert versions[1]["snapshot"]["employment_terms"] == "CDI 120k DA"
    stale = client.post(url(w, "/posting/approve"), json={"version": 1}, headers=hh)
    assert stale.status_code == 409
    p = client.post(url(w, "/posting/approve"), json={"version": p["version"]}, headers=hh).json()
    assert p["status"] == "approved"
    assert stage_of(w) == 4
    stage_rows = db.scalars(
        select(StatusHistory).where(StatusHistory.entity_type == "request_stage")
    ).all()
    assert [(r.from_status, r.to_status, r.reason) for r in stage_rows] == [
        ("3", "4", "posting_approved")
    ]
    # manager can read the posting; no more edits at stage 4
    assert client.get(url(w, "/posting"), headers=w["h"]["m"]).status_code == 200
    late = client.patch(
        url(w, "/posting"), json={"version": p["version"], "title": "x"}, headers=rh
    )
    assert late.status_code == 409 and late.json()["code"] == "wrong_stage"


# ---------------- strategy ----------------


def test_strategy_waits_for_stage_4(client, w):
    r = client.post(url(w, "/strategy"), headers=w["h"]["r"])
    assert r.status_code == 409 and r.json()["code"] == "wrong_stage"


def test_strategy_needs_channels_with_justification(client, w, mail):
    rh, hh = w["h"]["r"], w["h"]["h"]
    approved_posting(client, rh, hh, w["req"])
    s = client.post(url(w, "/strategy"), headers=rh).json()
    r = client.post(url(w, "/strategy/submit"), json={"version": s["version"]}, headers=rh)
    assert r.status_code == 422 and [d["field"] for d in r.json()["details"]] == ["channels"]
    s = client.patch(
        url(w, "/strategy"),
        json={
            "version": s["version"],
            "channels": [
                {"name": "LinkedIn", "justification": "Profils data"},
                {"name": "Salon", "justification": " "},
            ],
        },
        headers=rh,
    ).json()
    r = client.post(url(w, "/strategy/submit"), json={"version": s["version"]}, headers=rh)
    assert r.status_code == 422
    assert [d["field"] for d in r.json()["details"]] == ["channels[1].justification"]
    assert len(mail.outbox) == 2  # two different lists
    bad = client.patch(
        url(w, "/strategy"),
        json={"version": s["version"], "channels": [{"justification": "x"}]},
        headers=rh,
    )
    assert bad.status_code == 422


def test_strategy_approval_moves_to_stage_5_and_actions_are_marked_done(client, w):
    rh, hh = w["h"]["r"], w["h"]["h"]
    approved_posting(client, rh, hh, w["req"])
    s = approved_strategy(client, rh, hh, w["req"])
    assert s["status"] == "approved" and stage_of(w) == 5
    assert all(c["done_at"] is None for c in s["channels"])
    done = client.post(
        url(w, "/strategy/channels/0/done"), json={"version": s["version"]}, headers=rh
    )
    assert done.status_code == 200
    s = done.json()
    assert s["channels"][0]["done_at"] is not None and s["channels"][1]["done_at"] is None
    again = client.post(
        url(w, "/strategy/channels/0/done"), json={"version": s["version"]}, headers=rh
    )
    assert again.status_code == 409 and again.json()["code"] == "already_done"
    assert (
        client.post(
            url(w, "/strategy/channels/5/done"), json={"version": s["version"]}, headers=rh
        ).status_code
        == 404
    )
    assert (
        client.post(
            url(w, "/strategy/channels/1/done"), json={"version": 1}, headers=rh
        ).status_code
        == 409
    )
    assert (
        client.post(
            url(w, "/strategy/channels/-1/done"), json={"version": s["version"]}, headers=rh
        ).status_code
        == 422
    )
    assert (
        client.post(
            url(w, "/strategy/channels/1/done"), json={"version": s["version"]}, headers=hh
        ).status_code
        == 403
    )


def test_strategy_cannot_be_carried_out_before_approval(client, w):
    rh, hh = w["h"]["r"], w["h"]["h"]
    approved_posting(client, rh, hh, w["req"])
    s = client.post(url(w, "/strategy"), headers=rh).json()
    s = client.patch(
        url(w, "/strategy"),
        json={"version": s["version"], "channels": [{"name": "LinkedIn", "justification": "x"}]},
        headers=rh,
    ).json()
    r = client.post(url(w, "/strategy/channels/0/done"), json={"version": s["version"]}, headers=rh)
    assert r.status_code == 409


def test_strategy_return_loop(client, w):
    rh, hh = w["h"]["r"], w["h"]["h"]
    approved_posting(client, rh, hh, w["req"])
    s = client.post(url(w, "/strategy"), headers=rh).json()
    s = client.patch(
        url(w, "/strategy"),
        json={"version": s["version"], "channels": [{"name": "LinkedIn", "justification": "x"}]},
        headers=rh,
    ).json()
    s = client.post(url(w, "/strategy/submit"), json={"version": s["version"]}, headers=rh).json()
    s = client.post(
        url(w, "/strategy/return"),
        json={"version": s["version"], "comment": "Ajouter un canal"},
        headers=hh,
    ).json()
    assert s["status"] == "returned" and stage_of(w) == 4
    s = client.patch(
        url(w, "/strategy"),
        json={
            "version": s["version"],
            "channels": [
                {"name": "LinkedIn", "justification": "x"},
                {"name": "Emploitic", "justification": "y"},
            ],
        },
        headers=rh,
    ).json()
    s = client.post(url(w, "/strategy/submit"), json={"version": s["version"]}, headers=rh).json()
    assert s["status"] == "submitted"


# ---------------- evaluation grid ----------------


def test_manager_builds_grid_after_approval(client, w):
    mh = w["h"]["m"]
    r = client.put(url(w, "/grid"), json=GRID, headers=mh)
    assert r.status_code == 200
    g = r.json()
    assert g["version_no"] == 1 and g["locked"] is False and g["id"].startswith("grid_")
    assert [(c["label"], c["skill"], c["weight"]) for c in g["criteria"]] == [
        ("Maîtrise SQL", "SQL", 3),
        ("Communication", None, 1),
    ]
    assert "total" not in g
    # readable by HR and the assigned recruiter; not by an assessor
    assert client.get(url(w, "/grid"), headers=w["h"]["h"]).status_code == 200
    assert client.get(url(w, "/grid"), headers=w["h"]["r"]).status_code == 200


def test_grid_only_after_approval(client, w):
    sub = submitted_request(client, w["h"]["m"], title="Not yet")
    r = client.put(f"/requests/{sub['id']}/grid", json=GRID, headers=w["h"]["m"])
    assert r.status_code == 409 and r.json()["code"] == "wrong_stage"


def test_grid_roles_and_scope(client, w, make_user, auth):
    assert client.put(url(w, "/grid"), json=GRID, headers=w["h"]["h"]).status_code == 403
    assert (
        client.put(url(w, "/grid"), json=GRID, headers=auth(make_user(Role.MANAGER))).status_code
        == 404
    )
    # A recruiter who is not assigned to this job does not see it.
    assert (
        client.put(url(w, "/grid"), json=GRID, headers=auth(make_user(Role.RECRUITER))).status_code
        == 404
    )
    assert client.get(url(w, "/grid"), headers=auth(make_user(Role.ASSESSOR))).status_code == 403
    assert client.get(url(w, "/grid"), headers=w["h"]["m"]).status_code == 404  # none yet


def test_assigned_recruiter_builds_the_grid(client, w):
    r = client.put(url(w, "/grid"), json=GRID, headers=w["h"]["r"])
    assert r.status_code == 200 and r.json()["version_no"] == 1
    assert client.get(url(w, "/grid"), headers=w["h"]["m"]).json()["id"] == r.json()["id"]
    assert client.get(url(w, "/grid/versions"), headers=w["h"]["r"]).status_code == 200


@pytest.mark.parametrize(
    "payload",
    [
        {"criteria": []},
        {"criteria": [{"label": "A", "weight": 0}]},
        {"criteria": [{"label": "A", "weight": 1, "scale_max": 1}]},
        {"criteria": [{"label": "A", "weight": 1, "scale_max": 4, "score_meanings": {"5": "x"}}]},
        {"criteria": [{"label": "A", "weight": 1, "score_meanings": {"top": "x"}}]},
        {"criteria": [{"label": "A", "weight": 1}, {"label": " a ", "weight": 2}]},
        {"criteria": [{"label": "A", "weight": 1, "extra": True}]},
    ],
)
def test_grid_validation_422(client, w, payload):
    assert client.put(url(w, "/grid"), json=payload, headers=w["h"]["m"]).status_code == 422


def test_grid_skill_must_belong_to_the_request(client, w):
    r = client.put(
        url(w, "/grid"),
        json={"criteria": [{"label": "A", "skill": "Cobol", "weight": 1}]},
        headers=w["h"]["m"],
    )
    assert r.status_code == 422 and r.json()["details"] == [
        {"path": "body.criteria.0.skill", "code": "unknown_skill"}
    ]


def test_grid_edit_before_lock_uses_optimistic_version(client, w):
    mh = w["h"]["m"]
    g = client.put(url(w, "/grid"), json=GRID, headers=mh).json()
    assert client.put(url(w, "/grid"), json=GRID, headers=mh).status_code == 409  # version missing
    upd = client.put(
        url(w, "/grid"),
        json={"version": g["version"], "criteria": [{"label": "Only", "weight": 2}]},
        headers=mh,
    )
    assert upd.status_code == 200
    assert upd.json()["version_no"] == 1 and [c["label"] for c in upd.json()["criteria"]] == [
        "Only"
    ]
    stale = client.put(url(w, "/grid"), json={"version": g["version"], **GRID}, headers=mh)
    assert stale.status_code == 409


def test_locked_grid_needs_a_reason_and_creates_a_new_version(client, w):
    mh = w["h"]["m"]
    g = client.put(url(w, "/grid"), json=GRID, headers=mh).json()
    db = new_session()
    try:
        req = db.scalar(
            select(RecruitmentRequest).where(RecruitmentRequest.public_id == w["req"]["id"])
        )
        lock_grid(db, req)
        db.commit()
    finally:
        db.close()
    locked = client.get(url(w, "/grid"), headers=mh).json()
    assert locked["locked"] is True
    no_reason = client.put(url(w, "/grid"), json={"version": g["version"], **GRID}, headers=mh)
    assert no_reason.status_code == 422
    assert no_reason.json()["details"] == [
        {"path": "body.change_reason", "code": "reason_required"}
    ]
    r = client.put(
        url(w, "/grid"),
        json={
            "version": g["version"],
            "change_reason": "Ajout d'un critère",
            "criteria": GRID["criteria"] + [{"label": "Rigueur", "weight": 2}],
        },
        headers=mh,
    )
    assert r.status_code == 200
    new = r.json()
    assert (
        new["version_no"] == 2
        and new["locked"] is True
        and new["change_reason"] == "Ajout d'un critère"
    )
    versions = client.get(url(w, "/grid/versions"), headers=w["h"]["h"]).json()
    assert [(v["version_no"], len(v["criteria"])) for v in versions] == [(1, 2), (2, 3)]
    assert client.get(url(w, "/grid"), headers=mh).json()["version_no"] == 2


def test_lock_without_grid_is_refused(client, w):
    from app.core.errors import AppError

    db = new_session()
    try:
        req = db.scalar(
            select(RecruitmentRequest).where(RecruitmentRequest.public_id == w["req"]["id"])
        )
        with pytest.raises(AppError) as exc:
            lock_grid(db, req)
        assert exc.value.code == "grid_required"
    finally:
        db.rollback()
        db.close()


def test_stage_table_is_ordered_and_unique():
    from app.services.workflow.engine import STAGE_TABLE

    keys = [(t.from_stage, t.action) for t in STAGE_TABLE]
    assert len(set(keys)) == len(keys)
    assert all(t.to_stage != t.from_stage for t in STAGE_TABLE)
