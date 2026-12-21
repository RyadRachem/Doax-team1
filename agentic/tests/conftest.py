import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
import app.main
from app.core.permissions import clear_identity_cache
from app.main import create_app
from app.manager.draft import DraftUpdate
from app.roles.backend import RoleBackend
from app.schemas.recruitment import SkillCategory, SkillRequirement


def auth(user_id: str, role: str) -> dict[str, str]:
    """Headers for a test user: the fake /auth/me below reads the id and role back from the token."""
    return {"Authorization": f"Bearer test.{user_id}.{role}"}


def _fake_auth_me(request: httpx.Request) -> httpx.Response:
    token = request.headers.get("authorization", "").removeprefix("Bearer ")
    parts = token.split(".")
    if request.url.path != "/auth/me" or len(parts) != 3 or parts[0] != "test":
        return httpx.Response(401, json={"detail": "unauthorized"})
    return httpx.Response(200, json={"id": parts[1], "role": parts[2], "must_change_password": False})


@pytest.fixture(autouse=True)
def fake_auth_backend(monkeypatch):
    """Apps built without an explicit auth_backend check tokens against a fake /auth/me, never the network."""
    clear_identity_cache()
    monkeypatch.setattr(app.main, "RoleBackend",
                        lambda *args, **kwargs: RoleBackend(transport=httpx.MockTransport(_fake_auth_me)))
    yield
    clear_identity_cache()


class FakeLLM:
    """Scripted model: `extract` returns the queued updates in order, `ask` names the gap it asks about."""

    def __init__(self, updates: list[DraftUpdate] | None = None):
        self.updates = list(updates or [])
        self.asked: list[list[str]] = []

    def extract(self, draft, history, message):
        return self.updates.pop(0) if self.updates else DraftUpdate()

    def ask(self, draft, gaps, history, language):
        self.asked.append([g.key for g in gaps])
        return f"ASK:{gaps[0].key}"


MANAGER = auth("mgr-1", "manager")
OTHER_MANAGER = auth("mgr-2", "manager")
HR = auth("hr-1", "hr")
RECRUITER = auth("rec-1", "recruiter")


def skill(name: str, category: SkillCategory | None = None) -> SkillRequirement:
    return SkillRequirement(name=name, category=category)


@pytest.fixture
def make_client(tmp_path):
    def _make(updates=None, max_questions=6):
        llm = FakeLLM(updates)
        settings = Settings(sqlite_path=str(tmp_path / "test.db"), backend_mode="mock",
                            max_questions=max_questions, groq_api_key="")
        return TestClient(create_app(settings=settings, llm=llm)), llm
    return _make
