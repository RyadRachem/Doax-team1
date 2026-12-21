import pytest
from sqlalchemy import select

from app.models import AuditLog, Role, User
from tests.conftest import PASSWORD

NEW = {"full_name": "New Person", "email": "New.Person@Example.org", "role": "recruiter"}


def test_hr_creates_user_with_temporary_password(client, make_user, auth, db):
    hr = make_user(Role.HR)
    r = client.post("/users", json=NEW, headers=auth(hr))
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "new.person@example.org"
    assert body["must_change_password"] is True and body["id"].startswith("usr_")
    assert len(body["temporary_password"]) >= 10
    assert "password_hash" not in body
    # the temporary password works and forces a change
    login = client.post(
        "/auth/login", json={"email": body["email"], "password": body["temporary_password"]}
    )
    assert login.status_code == 200 and login.json()["must_change_password"] is True
    entry = db.scalar(select(AuditLog).where(AuditLog.action == "user_created"))
    assert entry is not None and entry.actor_id == hr.id
    assert "example.org" not in str(entry.after) and body["temporary_password"] not in str(
        entry.after
    )


@pytest.mark.parametrize(
    "role", [Role.MANAGER, Role.RECRUITER, Role.INTERNAL_EVALUATOR, Role.ASSESSOR]
)
def test_other_roles_cannot_manage_users(client, make_user, auth, role):
    user = make_user(role)
    headers = auth(user)
    assert client.post("/users", json=NEW, headers=headers).status_code == 403
    assert client.get("/users", headers=headers).status_code == 403
    assert client.get(f"/users/{user.public_id}", headers=headers).status_code == 403
    assert (
        client.patch(f"/users/{user.public_id}", json={"version": 1}, headers=headers).status_code
        == 403
    )


def test_users_require_authentication(client):
    assert client.get("/users").status_code == 401
    assert client.post("/users", json=NEW).status_code == 401


def test_duplicate_email_conflict(client, make_user, auth):
    hr = make_user(Role.HR)
    headers = auth(hr)
    assert client.post("/users", json=NEW, headers=headers).status_code == 201
    r = client.post("/users", json={**NEW, "email": "new.person@example.org"}, headers=headers)
    assert r.status_code == 409 and r.json()["code"] == "email_taken"


@pytest.mark.parametrize(
    "payload",
    [
        {**NEW, "role": "candidate"},
        {**NEW, "email": "not-an-email"},
        {**NEW, "extra": 1},
        {**NEW, "full_name": "   "},
        {"email": "a@b.co", "role": "hr"},
    ],
)
def test_create_user_validation_422(client, make_user, auth, payload):
    r = client.post("/users", json=payload, headers=auth(make_user(Role.HR)))
    assert r.status_code == 422 and r.json()["code"] == "validation_error"


def test_malformed_json_422(client, make_user, auth):
    headers = {**auth(make_user(Role.HR)), "Content-Type": "application/json"}
    r = client.post("/users", content=b"{not json", headers=headers)
    assert r.status_code == 422


def test_list_pagination_and_filters(client, make_user, auth):
    hr = make_user(Role.HR)
    for _ in range(5):
        make_user(Role.ASSESSOR)
    headers = auth(hr)
    r = client.get("/users", params={"page": 1, "page_size": 2}, headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 6 and len(body["items"]) == 2 and body["page_size"] == 2
    r = client.get("/users", params={"role": "assessor", "page_size": 100}, headers=headers)
    assert r.json()["total"] == 5
    for bad in ({"page": 0}, {"page_size": 0}, {"page_size": 101}, {"page": "x"}, {"role": "boss"}):
        assert client.get("/users", params=bad, headers=headers).status_code == 422


def test_get_unknown_user_404(client, make_user, auth):
    assert client.get("/users/usr_missing", headers=auth(make_user(Role.HR))).status_code == 404


def test_update_with_version_and_stale_conflict(client, make_user, auth):
    hr = make_user(Role.HR)
    other = make_user(Role.ASSESSOR)
    headers = auth(hr)
    r = client.patch(
        f"/users/{other.public_id}", json={"version": 1, "is_active": False}, headers=headers
    )
    assert r.status_code == 200 and r.json()["version"] == 2 and r.json()["is_active"] is False
    stale = client.patch(
        f"/users/{other.public_id}", json={"version": 1, "full_name": "X"}, headers=headers
    )
    assert stale.status_code == 409 and stale.json()["code"] == "stale_version"
    assert (
        client.post("/auth/login", json={"email": other.email, "password": PASSWORD}).status_code
        == 401
    )


def test_hr_cannot_lock_themselves_out(client, make_user, auth):
    hr = make_user(Role.HR)
    r = client.patch(
        f"/users/{hr.public_id}", json={"version": 1, "is_active": False}, headers=auth(hr)
    )
    assert r.status_code == 409 and r.json()["code"] == "self_lockout"


def test_internal_integer_ids_never_exposed(client, make_user, auth, db):
    hr = make_user(Role.HR)
    r = client.get("/users", headers=auth(hr))
    item = r.json()["items"][0]
    assert set(item) == {
        "id",
        "full_name",
        "email",
        "role",
        "is_active",
        "must_change_password",
        "version",
    }
    assert db.scalar(select(User.id).where(User.public_id == item["id"])) is not None
