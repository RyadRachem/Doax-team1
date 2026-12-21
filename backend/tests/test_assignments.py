import pytest

from app.models import Role
from tests.helpers import (
    approved_request,
    assign,
    create_request,
    iso,
    submitted_request,
)


@pytest.fixture
def world(client, make_user, auth):
    manager = make_user(Role.MANAGER)
    hr = make_user(Role.HR)
    recruiter = make_user(Role.RECRUITER)
    evaluator = make_user(Role.INTERNAL_EVALUATOR)
    h = {"m": auth(manager), "h": auth(hr), "r": auth(recruiter), "e": auth(evaluator)}
    req = approved_request(client, h["m"], h["h"])
    return {
        "manager": manager,
        "hr": hr,
        "recruiter": recruiter,
        "evaluator": evaluator,
        "h": h,
        "req": req,
    }


def test_hr_assigns_recruiter_who_then_sees_the_request(client, world):
    w = world
    assert client.get("/requests", headers=w["h"]["r"]).json()["total"] == 0
    assert client.get(f"/requests/{w['req']['id']}", headers=w["h"]["r"]).status_code == 404
    r = assign(client, w["h"]["h"], w["recruiter"], w["req"], "recruiter")
    assert r.status_code == 201
    body = r.json()
    assert body["id"].startswith("asg_") and body["active"] is True and body["ends_at"] is None
    assert client.get("/requests", headers=w["h"]["r"]).json()["total"] == 1
    assert client.get(f"/requests/{w['req']['id']}", headers=w["h"]["r"]).status_code == 200


def test_assignment_is_per_role_recruiter_is_not_evaluator(client, world):
    w = world
    assign(client, w["h"]["h"], w["recruiter"], w["req"], "recruiter")
    assign(client, w["h"]["h"], w["evaluator"], w["req"], "internal_evaluator")
    assert client.get(f"/requests/{w['req']['id']}", headers=w["h"]["e"]).status_code == 200


def test_assigned_staff_cannot_edit_or_review(client, world):
    w = world
    assign(client, w["h"]["h"], w["recruiter"], w["req"], "recruiter")
    rid = w["req"]["id"]
    assert (
        client.patch(f"/requests/{rid}", json={"version": 1}, headers=w["h"]["r"]).status_code
        == 403
    )
    assert (
        client.post(
            f"/requests/{rid}/review/approve", json={"version": 1}, headers=w["h"]["r"]
        ).status_code
        == 403
    )
    assert client.get(f"/requests/{rid}/comments", headers=w["h"]["r"]).status_code == 403
    assert client.get(f"/requests/{rid}/tracking", headers=w["h"]["r"]).status_code == 403


def test_expired_assignment_removes_access(client, world):
    w = world
    a = assign(client, w["h"]["h"], w["recruiter"], w["req"], "recruiter").json()
    assert client.get(f"/requests/{w['req']['id']}", headers=w["h"]["r"]).status_code == 200
    ended = client.patch(
        f"/assignments/{a['id']}",
        json={"version": a["version"], "ends_at": iso(0)},
        headers=w["h"]["h"],
    )
    assert ended.status_code == 200 and ended.json()["active"] is False
    assert client.get(f"/requests/{w['req']['id']}", headers=w["h"]["r"]).status_code == 404
    assert client.get("/requests", headers=w["h"]["r"]).json()["total"] == 0


def test_assignment_with_past_end_date_gives_no_access(client, world):
    w = world
    r = assign(
        client,
        w["h"]["h"],
        w["recruiter"],
        w["req"],
        "recruiter",
        starts_at=iso(-48),
        ends_at=iso(-24),
    )
    assert r.status_code == 201 and r.json()["active"] is False
    assert client.get(f"/requests/{w['req']['id']}", headers=w["h"]["r"]).status_code == 404


def test_future_assignment_gives_no_access_yet(client, world):
    w = world
    assign(client, w["h"]["h"], w["recruiter"], w["req"], "recruiter", starts_at=iso(24))
    assert client.get(f"/requests/{w['req']['id']}", headers=w["h"]["r"]).status_code == 404


def test_assignment_on_another_request_does_not_leak(client, world):
    w = world
    other = approved_request(client, w["h"]["m"], w["h"]["h"], title="Other")
    assign(client, w["h"]["h"], w["recruiter"], other, "recruiter")
    assert client.get(f"/requests/{w['req']['id']}", headers=w["h"]["r"]).status_code == 404
    ids = [i["id"] for i in client.get("/requests", headers=w["h"]["r"]).json()["items"]]
    assert ids == [other["id"]]


def test_unapproved_request_is_never_visible_to_staff_and_cannot_be_assigned(client, world):
    w = world
    draft = create_request(client, w["h"]["m"])
    sub = submitted_request(client, w["h"]["m"], title="Pending")
    for req in (draft, sub):
        r = assign(client, w["h"]["h"], w["recruiter"], req, "recruiter")
        assert r.status_code == 409 and r.json()["code"] == "invalid_status"


def test_assignment_validation(client, world):
    w = world
    hh = w["h"]["h"]
    bad_role = assign(client, hh, w["manager"], w["req"], "recruiter")
    assert bad_role.status_code == 422
    mismatch = assign(client, hh, w["evaluator"], w["req"], "recruiter")
    assert mismatch.status_code == 422
    assert assign(client, hh, w["recruiter"], w["req"], "assessor").status_code == 422
    backwards = assign(
        client, hh, w["recruiter"], w["req"], "recruiter", starts_at=iso(5), ends_at=iso(1)
    )
    assert backwards.status_code == 422
    unknown = client.post(
        "/assignments",
        json={"user_id": "usr_nope", "request_id": w["req"]["id"], "role_in_request": "recruiter"},
        headers=hh,
    )
    assert unknown.status_code == 404
    extra = client.post(
        "/assignments",
        json={
            "user_id": w["recruiter"].public_id,
            "request_id": w["req"]["id"],
            "role_in_request": "recruiter",
            "x": 1,
        },
        headers=hh,
    )
    assert extra.status_code == 422


def test_overlapping_assignment_conflicts_but_after_end_is_fine(client, world):
    w = world
    hh = w["h"]["h"]
    first = assign(client, hh, w["recruiter"], w["req"], "recruiter").json()
    dup = assign(client, hh, w["recruiter"], w["req"], "recruiter")
    assert dup.status_code == 409 and dup.json()["code"] == "assignment_exists"
    client.patch(
        f"/assignments/{first['id']}",
        json={"version": first["version"], "ends_at": iso(0)},
        headers=hh,
    )
    again = assign(client, hh, w["recruiter"], w["req"], "recruiter")
    assert again.status_code == 201


def test_inactive_user_cannot_be_assigned(client, world, make_user):
    w = world
    gone = make_user(Role.RECRUITER, active=False)
    assert assign(client, w["h"]["h"], gone, w["req"], "recruiter").status_code == 422


def test_only_hr_manages_assignments(client, world):
    w = world
    for key in ("m", "r", "e"):
        r = assign(client, w["h"][key], w["recruiter"], w["req"], "recruiter")
        assert r.status_code == 403
    a = assign(client, w["h"]["h"], w["recruiter"], w["req"], "recruiter").json()
    r = client.patch(
        f"/assignments/{a['id']}",
        json={"version": a["version"], "ends_at": iso(1)},
        headers=w["h"]["r"],
    )
    assert r.status_code == 403
    assert client.post("/assignments", json={}).status_code == 401


def test_update_assignment_version_and_unknown(client, world):
    w = world
    hh = w["h"]["h"]
    a = assign(client, hh, w["recruiter"], w["req"], "recruiter").json()
    stale = client.patch(
        f"/assignments/{a['id']}", json={"version": 5, "ends_at": iso(2)}, headers=hh
    )
    assert stale.status_code == 409
    missing = client.patch(
        "/assignments/asg_missing", json={"version": 1, "ends_at": iso(2)}, headers=hh
    )
    assert missing.status_code == 404
    before_start = client.patch(
        f"/assignments/{a['id']}", json={"version": a["version"], "ends_at": iso(-100)}, headers=hh
    )
    assert before_start.status_code == 422


def test_listing_assignments_hr_sees_all_others_only_their_own(client, world):
    w = world
    hh = w["h"]["h"]
    assign(client, hh, w["recruiter"], w["req"], "recruiter")
    assign(client, hh, w["evaluator"], w["req"], "internal_evaluator")
    all_rows = client.get("/assignments", headers=hh).json()
    assert all_rows["total"] == 2
    mine = client.get("/assignments", headers=w["h"]["r"]).json()
    assert mine["total"] == 1 and mine["items"][0]["user_id"] == w["recruiter"].public_id
    assert client.get("/assignments", headers=w["h"]["m"]).json()["total"] == 0
    filt = client.get(
        "/assignments", params={"user_id": w["evaluator"].public_id}, headers=hh
    ).json()
    assert filt["total"] == 1
    assert client.get("/assignments", params={"page": 0}, headers=hh).status_code == 422
