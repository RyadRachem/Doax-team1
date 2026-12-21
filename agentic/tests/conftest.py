import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.manager.draft import DraftUpdate
from app.schemas.recruitment import SkillCategory, SkillRequirement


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


MANAGER = {"X-User-Id": "mgr-1", "X-User-Role": "manager"}
OTHER_MANAGER = {"X-User-Id": "mgr-2", "X-User-Role": "manager"}
HR = {"X-User-Id": "hr-1", "X-User-Role": "hr"}
RECRUITER = {"X-User-Id": "rec-1", "X-User-Role": "recruiter"}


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
