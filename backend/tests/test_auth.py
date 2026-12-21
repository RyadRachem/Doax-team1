import time

import jwt
from sqlalchemy import select, text

from app.core.config import get_settings
from app.models import AuditLog, RefreshToken, Role, User
from tests.conftest import PASSWORD


def test_login_success_returns_tokens(client, make_user):
    user = make_user(Role.MANAGER)
    r = client.post("/auth/login", json={"email": user.email, "password": PASSWORD})
    assert r.status_code == 200
    body = r.json()
    assert body["token_type"] == "bearer" and body["expires_in"] == 900
    claims = jwt.decode(body["access_token"], get_settings().jwt_secret, algorithms=["HS256"])
    assert claims["sub"] == user.public_id and claims["role"] == "manager"
    assert {"jti", "exp"} <= claims.keys()
    assert claims["exp"] - claims["iat"] == 900


def test_login_failures_are_indistinguishable(client, make_user):
    user = make_user(Role.HR)
    disabled = make_user(Role.HR, active=False)
    bodies = []
    for email, pw in [
        (user.email, "wrong-password-1"),
        ("nobody@example.org", PASSWORD),
        (disabled.email, PASSWORD),
    ]:
        r = client.post("/auth/login", json={"email": email, "password": pw})
        assert r.status_code == 401
        body = r.json()
        body.pop("request_id")
        bodies.append(body)
    assert bodies[0] == bodies[1] == bodies[2]
    assert bodies[0]["code"] == "invalid_credentials"


def test_failed_login_is_audited_with_masked_email(client, db):
    client.post("/auth/login", json={"email": "victim@example.org", "password": "SECRET-guess-1"})
    rows = db.scalars(select(AuditLog).where(AuditLog.action == "login_failed")).all()
    assert len(rows) == 1
    dumped = str(rows[0].after) + str(rows[0].before)
    assert "victim@example.org" not in dumped and "SECRET-guess-1" not in dumped
    assert rows[0].after["email_masked"] == "v***@example.org"
    assert rows[0].request_id


def test_login_rate_limited_per_email(client, make_user, monkeypatch):
    monkeypatch.setenv("RATE_LOGIN_EMAIL", "3/900")
    get_settings.cache_clear()
    try:
        for _ in range(3):
            assert (
                client.post(
                    "/auth/login", json={"email": "a@example.org", "password": "x"}
                ).status_code
                == 401
            )
        r = client.post("/auth/login", json={"email": "a@example.org", "password": "x"})
        assert r.status_code == 429 and r.json()["code"] == "rate_limited"
        assert "Retry-After" in r.headers
        # another email is unaffected
        assert (
            client.post("/auth/login", json={"email": "b@example.org", "password": "x"}).status_code
            == 401
        )
    finally:
        get_settings.cache_clear()


def test_login_rate_limited_per_ip(client, monkeypatch):
    monkeypatch.setenv("RATE_LOGIN_IP", "4/60")
    get_settings.cache_clear()
    try:
        codes = [
            client.post(
                "/auth/login", json={"email": f"u{i}@example.org", "password": "x"}
            ).status_code
            for i in range(6)
        ]
        assert codes == [401, 401, 401, 401, 429, 429]
    finally:
        get_settings.cache_clear()


def test_me_and_missing_or_bad_token(client, make_user, auth):
    user = make_user(Role.RECRUITER)
    r = client.get("/auth/me", headers=auth(user))
    assert r.status_code == 200 and r.json()["id"] == user.public_id
    assert r.json()["role"] == "recruiter"
    assert client.get("/auth/me").status_code == 401
    r = client.get("/auth/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert r.status_code == 401 and r.headers["WWW-Authenticate"] == "Bearer"


def test_expired_token_rejected(client, make_user):
    user = make_user(Role.HR)
    token = jwt.encode(
        {"sub": user.public_id, "role": "hr", "jti": "x", "exp": int(time.time()) - 5},
        get_settings().jwt_secret,
        algorithm="HS256",
    )
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_token_signed_with_other_secret_or_alg_none_rejected(client, make_user):
    user = make_user(Role.HR)
    claims = {"sub": user.public_id, "role": "hr", "jti": "x", "exp": int(time.time()) + 600}
    forged = jwt.encode(claims, "another-secret-another-secret-12345678", algorithm="HS256")
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401
    none_alg = jwt.encode(claims, None, algorithm="none")
    assert (
        client.get("/auth/me", headers={"Authorization": f"Bearer {none_alg}"}).status_code == 401
    )


def test_disabled_user_rejected_immediately(client, make_user, auth, db):
    user = make_user(Role.HR)
    headers = auth(user)
    assert client.get("/auth/me", headers=headers).status_code == 200
    db.execute(text("UPDATE users SET is_active = false WHERE id = :i"), {"i": user.id})
    db.commit()
    assert client.get("/auth/me", headers=headers).status_code == 401


def test_role_change_invalidates_old_token(client, make_user, auth, db):
    user = make_user(Role.MANAGER)
    headers = auth(user)
    db.execute(text("UPDATE users SET role = 'hr' WHERE id = :i"), {"i": user.id})
    db.commit()
    assert client.get("/auth/me", headers=headers).status_code == 401


def test_refresh_rotates_and_stores_only_hash(client, make_user, login, db):
    user = make_user(Role.HR)
    first = login(user)
    r = client.post("/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert r.status_code == 200
    second = r.json()
    assert second["refresh_token"] != first["refresh_token"]
    stored = db.scalars(select(RefreshToken.token_hash)).all()
    assert len(stored) == 2 and all(len(h) == 64 for h in stored)
    assert first["refresh_token"] not in stored and second["refresh_token"] not in stored
    families = {f for (f,) in db.execute(select(RefreshToken.family_id))}
    assert len(families) == 1


def test_refresh_reuse_revokes_whole_family(client, make_user, login, db):
    user = make_user(Role.HR)
    first = login(user)
    second = client.post("/auth/refresh", json={"refresh_token": first["refresh_token"]}).json()
    # attacker replays the already-rotated token
    r = client.post("/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert r.status_code == 401
    # the legitimate newest token is now dead too
    r = client.post("/auth/refresh", json={"refresh_token": second["refresh_token"]})
    assert r.status_code == 401
    assert db.scalar(select(RefreshToken).where(RefreshToken.revoked_at.is_(None))) is None
    assert db.scalar(select(AuditLog).where(AuditLog.action == "refresh_token_reuse")) is not None


def test_refresh_unknown_token_401(client):
    r = client.post("/auth/refresh", json={"refresh_token": "x" * 40})
    assert r.status_code == 401


def test_refresh_for_disabled_user_401(client, make_user, login, db):
    user = make_user(Role.HR)
    tokens = login(user)
    db.execute(text("UPDATE users SET is_active = false WHERE id = :i"), {"i": user.id})
    db.commit()
    r = client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 401


def test_logout_revokes_family(client, make_user, login):
    user = make_user(Role.HR)
    tokens = login(user)
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    r = client.post(
        "/auth/logout", json={"refresh_token": tokens["refresh_token"]}, headers=headers
    )
    assert r.status_code == 204
    r = client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 401


def test_logout_without_token_revokes_all(client, make_user, login):
    user = make_user(Role.HR)
    a, b = login(user), login(user)
    headers = {"Authorization": f"Bearer {a['access_token']}"}
    assert client.post("/auth/logout", json={}, headers=headers).status_code == 204
    for t in (a, b):
        assert (
            client.post("/auth/refresh", json={"refresh_token": t["refresh_token"]}).status_code
            == 401
        )


def test_logout_cannot_revoke_someone_elses_token(client, make_user, login):
    alice, bob = make_user(Role.HR), make_user(Role.HR)
    bob_tokens = login(bob)
    headers = {"Authorization": f"Bearer {login(alice)['access_token']}"}
    client.post(
        "/auth/logout", json={"refresh_token": bob_tokens["refresh_token"]}, headers=headers
    )
    r = client.post("/auth/refresh", json={"refresh_token": bob_tokens["refresh_token"]})
    assert r.status_code == 200


def test_must_change_password_blocks_everything_but_me_and_change(client, make_user, login):
    user = make_user(Role.HR, must_change=True)
    tokens = login(user)
    assert tokens["must_change_password"] is True
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    assert client.get("/auth/me", headers=headers).status_code == 200
    r = client.get("/users", headers=headers)
    assert r.status_code == 403 and r.json()["code"] == "password_change_required"

    r = client.post(
        "/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "a-brand-new-password"},
        headers=headers,
    )
    assert r.status_code == 200
    new = r.json()
    assert new["must_change_password"] is False
    new_headers = {"Authorization": f"Bearer {new['access_token']}"}
    assert client.get("/users", headers=new_headers).status_code == 200
    # old password no longer works, new one does
    assert (
        client.post("/auth/login", json={"email": user.email, "password": PASSWORD}).status_code
        == 401
    )
    ok = client.post("/auth/login", json={"email": user.email, "password": "a-brand-new-password"})
    assert ok.status_code == 200


def test_change_password_revokes_old_refresh_tokens(client, make_user, login):
    user = make_user(Role.HR)
    old = login(user)
    headers = {"Authorization": f"Bearer {old['access_token']}"}
    client.post(
        "/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "another-good-password"},
        headers=headers,
    )
    r = client.post("/auth/refresh", json={"refresh_token": old["refresh_token"]})
    assert r.status_code == 401


def test_change_password_validation(client, make_user, auth):
    user = make_user(Role.HR)
    headers = auth(user)
    wrong = client.post(
        "/auth/change-password",
        json={"current_password": "nope-nope-nope", "new_password": "a-brand-new-password"},
        headers=headers,
    )
    assert wrong.status_code == 422
    short = client.post(
        "/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "short"},
        headers=headers,
    )
    assert short.status_code == 422
    assert short.json()["details"] == [{"path": "body.new_password", "code": "password_too_short"}]
    same = client.post(
        "/auth/change-password",
        json={"current_password": PASSWORD, "new_password": PASSWORD},
        headers=headers,
    )
    assert same.status_code == 422


def test_passwords_stored_with_argon2(make_user, db):
    user = make_user(Role.HR)
    stored = db.scalar(select(User.password_hash).where(User.id == user.id))
    assert stored.startswith("$argon2")
