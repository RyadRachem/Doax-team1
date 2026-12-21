import pytest
import sqlalchemy as sa
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.core.config import DEFAULT_HR_PASSWORD, DEFAULT_JWT_SECRET, Settings, get_settings
from app.core.database import build_engine
from app.main import create_app
from app.models import AuditLog, Base, Role, User


def test_prod_refuses_default_secrets():
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(app_env="prod", jwt_secret=DEFAULT_JWT_SECRET, first_hr_password="x" * 16)
    with pytest.raises(ValidationError, match="FIRST_HR_PASSWORD"):
        Settings(app_env="prod", jwt_secret="s" * 40, first_hr_password=DEFAULT_HR_PASSWORD)
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(app_env="prod", jwt_secret="short", first_hr_password="x" * 16)
    assert (
        Settings(app_env="prod", jwt_secret="s" * 40, first_hr_password="x" * 16).app_env == "prod"
    )
    assert Settings(app_env="dev").docs_enabled is True


def test_docs_off_in_prod(monkeypatch):
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("JWT_SECRET", "p" * 40)
    monkeypatch.setenv("FIRST_HR_PASSWORD", "a-real-password-1")
    get_settings.cache_clear()
    try:
        app = create_app()
        with TestClient(app, raise_server_exceptions=False) as c:
            for path in ("/docs", "/openapi.json", "/redoc"):
                assert c.get(path).status_code == 404
            assert "Strict-Transport-Security" in c.get("/health").headers
    finally:
        get_settings.cache_clear()


def test_docs_on_in_non_prod(client):
    assert client.get("/openapi.json").status_code == 200
    assert client.get("/docs").status_code == 200


def test_invalid_app_env_rejected():
    with pytest.raises(ValidationError):
        Settings(app_env="staging")


def test_audit_log_is_append_only(make_user, db):
    user = make_user(Role.HR)
    db.add(AuditLog(actor_id=user.id, action="x", entity_type="user"))
    db.commit()
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(text("UPDATE audit_logs SET action = 'tampered'"))
    db.rollback()
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(text("DELETE FROM audit_logs"))
    db.rollback()
    assert db.scalar(select(AuditLog.action)) == "x"


def test_request_is_committed_before_response_and_rolled_back_on_error(app, make_user, auth, db):
    hr = make_user(Role.HR)
    headers = auth(hr)
    with TestClient(app, raise_server_exceptions=False) as c:
        ok = c.post(
            "/users",
            json={"full_name": "A B", "email": "ab@example.org", "role": "assessor"},
            headers=headers,
        )
        # visible from a different connection as soon as the response arrives
        assert ok.status_code == 201
        assert db.scalar(select(User.id).where(User.email == "ab@example.org")) is not None
        # a failing request writes nothing: duplicate email conflicts, no extra audit row
        before = db.scalar(select(sa.func.count()).select_from(AuditLog))
        db.rollback()
        dup = c.post(
            "/users",
            json={"full_name": "A B", "email": "ab@example.org", "role": "assessor"},
            headers=headers,
        )
        assert dup.status_code == 409
        db.rollback()
        after = db.scalar(select(sa.func.count()).select_from(AuditLog))
        assert after == before


def test_models_match_migrations():
    """Drift guard: the migrated schema must equal the SQLAlchemy models."""
    engine = build_engine(get_settings())
    with engine.connect() as conn:
        ctx = MigrationContext.configure(conn, opts={"compare_type": True})
        diff = compare_metadata(ctx, Base.metadata)
    engine.dispose()
    assert diff == [], diff
