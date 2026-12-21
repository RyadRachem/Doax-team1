import logging

import pytest
from fastapi.testclient import TestClient

from app.core.errors import AppError
from app.main import create_app
from app.middleware.logging import mask_path
from app.models import Role

ORIGIN = "http://localhost:3000"
SECURITY = [
    "X-Content-Type-Options",
    "X-Frame-Options",
    "Referrer-Policy",
    "Content-Security-Policy",
]


def assert_common_headers(r):
    assert r.headers.get("X-Request-ID")
    assert r.headers["Access-Control-Allow-Origin"] == ORIGIN
    for h in SECURITY:
        assert h in r.headers, h
    assert r.headers["Referrer-Policy"] == "no-referrer"


def assert_error_shape(r, status, code=None):
    body = r.json()
    assert r.status_code == status
    assert set(body) == {"code", "message", "details", "request_id"}
    assert body["request_id"] == r.headers["X-Request-ID"]
    if code:
        assert body["code"] == code


@pytest.fixture
def boom_client():
    app = create_app()

    def boom():
        raise RuntimeError("SELECT secret FROM users -- leaked?")

    def teapot():
        raise AppError(409, "demo_conflict", "demo")

    app.add_api_route("/__boom", boom)
    app.add_api_route("/__conflict", teapot)
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def test_headers_on_401(client):
    r = client.get("/auth/me", headers={"Origin": ORIGIN})
    assert_error_shape(r, 401, "not_authenticated")
    assert_common_headers(r)


def test_headers_on_404_unknown_route_uses_error_shape(client):
    r = client.get("/nope", headers={"Origin": ORIGIN})
    assert_error_shape(r, 404, "not_found")
    assert_common_headers(r)


def test_headers_on_405(client):
    r = client.put("/health", headers={"Origin": ORIGIN})
    assert_error_shape(r, 405, "method_not_allowed")


def test_headers_on_422_without_input_values(client):
    r = client.post(
        "/auth/login",
        json={"email": "a@b.co", "password": "TOPSECRETVALUE", "unknown": "LEAKYVALUE"},
        headers={"Origin": ORIGIN},
    )
    assert_error_shape(r, 422, "validation_error")
    assert_common_headers(r)
    assert "TOPSECRETVALUE" not in r.text and "LEAKYVALUE" not in r.text
    assert r.json()["details"] == [{"path": "body.unknown", "code": "extra_forbidden"}]


def test_headers_on_500_and_no_leak(boom_client):
    r = boom_client.get("/__boom", headers={"Origin": ORIGIN})
    assert_error_shape(r, 500, "internal_error")
    assert_common_headers(r)
    assert "SELECT" not in r.text and "secret" not in r.text and "Traceback" not in r.text


def test_app_error_shape(boom_client):
    r = boom_client.get("/__conflict")
    assert_error_shape(r, 409, "demo_conflict")


def test_request_id_is_generated_and_safe_incoming_id_is_kept(client):
    r1, r2 = client.get("/health"), client.get("/health")
    assert r1.headers["X-Request-ID"] != r2.headers["X-Request-ID"]
    kept = client.get("/health", headers={"X-Request-ID": "trace-12345678"})
    assert kept.headers["X-Request-ID"] == "trace-12345678"
    bad = client.get("/health", headers={"X-Request-ID": "bad id with spaces\t<script>"})
    assert bad.headers["X-Request-ID"] != "bad id with spaces\t<script>"


def test_middleware_order_outermost_first(app):
    assert [m.cls.__name__ for m in app.user_middleware] == [
        "RequestIdMiddleware",
        "AccessLogMiddleware",
        "TrustedHostMiddleware",
        "CORSMiddleware",
        "SecurityHeadersMiddleware",
        "CatchAllErrorMiddleware",
        "BodyLimitMiddleware",
        "RateLimitMiddleware",
    ]


def test_outer_middleware_wraps_inner_responses(client, monkeypatch):
    """Request ID (outermost) must reach responses produced by the innermost layers."""
    monkeypatch.setenv("RATE_LOGIN_IP", "1/60")
    from app.core.config import get_settings

    get_settings.cache_clear()
    try:
        client.post("/auth/login", json={"email": "a@b.co", "password": "x"})
        r = client.post(
            "/auth/login", json={"email": "a@b.co", "password": "x"}, headers={"Origin": ORIGIN}
        )
        assert_error_shape(r, 429, "rate_limited")
        assert_common_headers(r)
    finally:
        get_settings.cache_clear()


def test_trusted_hosts_rejects_unknown_host(client):
    r = client.get("/health", headers={"Host": "evil.example.com"})
    assert r.status_code == 400 and r.headers.get("X-Request-ID")


def test_cors_preflight_and_unlisted_origin(client):
    ok = client.options(
        "/users",
        headers={"Origin": ORIGIN, "Access-Control-Request-Method": "POST"},
    )
    assert ok.status_code == 200 and ok.headers["Access-Control-Allow-Origin"] == ORIGIN
    other = client.get("/health", headers={"Origin": "http://evil.example"})
    assert "Access-Control-Allow-Origin" not in other.headers


def test_body_limit_default_413_by_content_length(client, make_user, auth):
    headers = {**auth(make_user(Role.HR)), "Content-Type": "application/json"}
    r = client.post("/users", content=b"x" * 1_100_000, headers=headers)
    assert_error_shape(r, 413, "payload_too_large")


def test_body_limit_413_when_streaming_without_content_length(client):
    def gen():
        for _ in range(12):
            yield b"x" * 100_000

    r = client.post("/auth/login", content=gen(), headers={"Content-Type": "application/json"})
    assert_error_shape(r, 413, "payload_too_large")


def test_import_route_limit_is_512kb(app):
    from app.middleware.body_limit import BodyLimitMiddleware

    mw = BodyLimitMiddleware(app, default=1_000_000, upload=10_000_000, internal=512 * 1024)
    assert mw.limit_for("/api/internal/candidates/import") == 512 * 1024
    assert mw.limit_for("/applications/app_x/documents") == 10_000_000
    assert mw.limit_for("/public/candidate/tok/documents") == 10_000_000
    assert mw.limit_for("/users") == 1_000_000


def test_link_tokens_masked_in_paths():
    assert mask_path("/public/candidate/SECRETTOKEN/interview/confirm") == (
        "/public/candidate/***/interview/confirm"
    )
    assert mask_path("/users") == "/users"


def test_access_log_has_user_status_duration_and_no_secrets(client, make_user, auth, caplog):
    user = make_user(Role.HR)
    headers = auth(user)
    with caplog.at_level(logging.INFO, logger="doxa.access"):
        client.get("/auth/me?token=QUERYSECRET", headers=headers)
        client.get("/public/candidate/LINKTOKEN123/x")
        client.post("/auth/login", json={"email": user.email, "password": "LEAKME-password"})
    records = [r for r in caplog.records if r.name == "doxa.access"]
    assert len(records) >= 3
    text = "\n".join(r.getMessage() for r in records)
    for secret in (
        "QUERYSECRET",
        "LINKTOKEN123",
        "LEAKME-password",
        user.email,
        headers["Authorization"],
    ):
        assert secret not in text
    me = next(r.getMessage() for r in records if '"/auth/me"' in r.getMessage())
    for key in (
        '"method": "GET"',
        f'"user": "{user.public_id}"',
        '"status": 200',
        "duration_ms",
        "request_id",
    ):
        assert key in me


def test_security_headers_hsts_only_in_prod(client):
    assert "Strict-Transport-Security" not in client.get("/health").headers


def test_health_ok_and_open(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_database_unavailable_gives_503(app):
    from sqlalchemy.exc import OperationalError

    from app.dependencies.db import get_db

    def broken():
        raise OperationalError("SELECT 1", {}, Exception("connection refused host=db.internal"))
        yield  # pragma: no cover

    app.dependency_overrides[get_db] = broken
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.get("/health", headers={"Origin": ORIGIN})
    assert_error_shape(r, 503, "database_unavailable")
    assert_common_headers(r)
    assert "db.internal" not in r.text and "SELECT" not in r.text


def test_integrity_error_gives_409(app):
    from sqlalchemy.exc import IntegrityError

    from app.dependencies.db import get_db

    def broken():
        raise IntegrityError("INSERT INTO t", {}, Exception("duplicate key value (secret@x.org)"))
        yield  # pragma: no cover

    app.dependency_overrides[get_db] = broken
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.get("/health")
    assert_error_shape(r, 409, "integrity_error")
    assert "secret@x.org" not in r.text and "INSERT" not in r.text
