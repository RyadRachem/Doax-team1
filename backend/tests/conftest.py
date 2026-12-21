import os
from pathlib import Path

from dotenv import dotenv_values

# --- Environment must be set before the app (and its cached settings) is imported. ---
_ROOT = Path(__file__).resolve().parents[1]
_dotenv = dotenv_values(_ROOT / ".env")
_db_url = os.environ.get("DATABASE_URL") or _dotenv.get("DATABASE_URL") or ""
# Tests use the direct endpoint (no pooler) and their own schema, never the dev data.
os.environ["DATABASE_URL"] = _db_url.replace("-pooler", "")
os.environ.setdefault("DB_HOSTADDR", _dotenv.get("DB_HOSTADDR") or "")
os.environ["DB_SCHEMA"] = "doxa_test"
os.environ["APP_ENV"] = "test"
os.environ["EMAIL_BACKEND"] = "memory"
os.environ["JWT_SECRET"] = "test-secret-test-secret-test-secret-123456"
os.environ["LINK_SIGNING_SECRET"] = "test-link-secret-test-link-secret-123456"
os.environ["ALLOWED_HOSTS"] = "testserver,localhost"
os.environ["CORS_ORIGINS"] = "http://localhost:3000"
import tempfile  # noqa: E402

os.environ["STORAGE_DIR"] = tempfile.mkdtemp(prefix="doxa-test-storage-")
os.environ["INTERNAL_API_KEYS"] = "test-service-key-test-service-key-0001"
os.environ["RATE_LIMIT_REDIS_URL"] = ""

import pytest  # noqa: E402
import sqlalchemy as sa  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from alembic import command  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.database import build_engine, new_session  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.main import create_app  # noqa: E402
from app.middleware.rate_limit import store  # noqa: E402
from app.models import Role, User  # noqa: E402
from app.services.email import memory_sender  # noqa: E402

PASSWORD = "correct-horse-battery"


@pytest.fixture(scope="session", autouse=True)
def database():
    settings = get_settings()
    assert settings.db_schema == "doxa_test", "tests must never run outside the test schema"
    # Admin engine without search_path to create/drop the schema.
    admin = build_engine(settings.model_copy(update={"db_schema": ""}))
    with admin.begin() as c:
        c.execute(sa.text("DROP SCHEMA IF EXISTS doxa_test CASCADE"))
        c.execute(sa.text("CREATE SCHEMA doxa_test"))
    admin.dispose()
    command.upgrade(Config(str(_ROOT / "alembic.ini")), "head")
    yield


@pytest.fixture(autouse=True)
def clean(database):
    """Committed data, truncated between tests (real concurrency tests need committed rows)."""
    engine = build_engine(get_settings())
    with engine.begin() as c:
        names = c.execute(
            sa.text(
                "SELECT tablename FROM pg_tables "
                "WHERE schemaname = 'doxa_test' AND tablename <> 'alembic_version'"
            )
        ).scalars()
        tables = ", ".join(f'doxa_test."{n}"' for n in names)
        c.execute(sa.text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    engine.dispose()
    store.clear()
    mail = memory_sender()
    mail.outbox.clear()
    mail.fail = False
    mail.unknown = False
    yield


@pytest.fixture
def app():
    return create_app()


@pytest.fixture
def client(app):
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture
def make_user():
    counter = {"n": 0}

    def _make(
        role: Role = Role.HR,
        *,
        password: str = PASSWORD,
        must_change: bool = False,
        active: bool = True,
        email: str | None = None,
    ) -> User:
        counter["n"] += 1
        db = new_session()
        try:
            user = User(
                full_name=f"Test {role.value} {counter['n']}",
                email=email or f"{role.value}{counter['n']}@example.org",
                password_hash=hash_password(password),
                role=role,
                is_active=active,
                must_change_password=must_change,
            )
            db.add(user)
            db.commit()
            return user
        finally:
            db.close()

    return _make


@pytest.fixture
def login(client):
    def _login(user: User, password: str = PASSWORD) -> dict:
        r = client.post("/auth/login", json={"email": user.email, "password": password})
        assert r.status_code == 200, r.text
        return r.json()

    return _login


@pytest.fixture
def auth(login):
    def _auth(user: User) -> dict:
        return {"Authorization": f"Bearer {login(user)['access_token']}"}

    return _auth


@pytest.fixture
def db():
    session = new_session()
    yield session
    session.rollback()
    session.close()


@pytest.fixture
def mail():
    return memory_sender()


from tests.pipeline import pipe  # noqa: E402,F401  (fixture for stages 5-9)
