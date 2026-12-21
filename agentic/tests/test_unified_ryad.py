"""Tests for unified Bearer auth, unified LLM gateway, candidate messaging, and SSE streaming."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import httpx
from fastapi.testclient import TestClient
from langchain_core.messages import HumanMessage

from app.actions.candidate_message import DraftCandidateMessage
from app.core.config import Settings
from app.core.llm import UnifiedGatewayChatModel
from app.core.permissions import clear_identity_cache
from app.database.connection import init_db
from app.llm import LLM
from app.main import create_app
from app.roles.backend import RoleBackend
from app.runtime.action_service import ActionService
from app.runtime.pending import PendingActionStore
from app.tools.backend_client import MockBackendClient


class _FakeTransport:
    provider = "fake"

    def __init__(self):
        self.model = "fake-model"
        self.calls = 0

    def _complete(self, messages, temperature, *, json_mode):
        self.calls += 1
        return '{"ok": true}', 10, 5


def _mock_auth_backend() -> RoleBackend:
    def handler(req: httpx.Request) -> httpx.Response:
        auth = req.headers.get("authorization", "")
        if auth == "Bearer tok-eval":
            return httpx.Response(200, json={"id": "eval-1", "role": "internal_evaluator", "must_change_password": False})
        if auth == "Bearer tok-pw":
            return httpx.Response(200, json={"id": "eval-2", "role": "internal_evaluator", "must_change_password": True})
        return httpx.Response(401, json={"detail": "unauthorized"})

    return RoleBackend(transport=httpx.MockTransport(handler))


class UnifiedIntegrationTests(unittest.TestCase):
    def setUp(self):
        clear_identity_cache()
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db_path = str(Path(self.temp.name) / "agentic.db")
        init_db(self.db_path)

    def test_bearer_auth_and_reject_dev_headers(self):
        settings = Settings(sqlite_path=self.db_path, backend_mode="mock", orchestrator_mode="code")
        app = create_app(settings=settings, auth_backend=_mock_auth_backend())
        client = TestClient(app)

        # Dev headers alone are rejected
        r = client.post("/orchestrations", json={"recruitment": "Data"},
                        headers={"X-User-Id": "eval-1", "X-User-Role": "internal_evaluator"})
        self.assertEqual(r.status_code, 401)

        # must_change_password=True is forbidden
        r = client.post("/orchestrations", json={"recruitment": "Data"},
                        headers={"Authorization": "Bearer tok-pw"})
        self.assertEqual(r.status_code, 403)

        # Valid Bearer token works and streams SSE
        r = client.post("/orchestrations/stream", json={"recruitment": "Data"},
                        headers={"Authorization": "Bearer tok-eval"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/event-stream", r.headers["content-type"])
        self.assertIn("event: status", r.text)
        self.assertIn("event: done", r.text)
        self.assertIn('"event_schema_version": "1.0"', r.text)

    def test_unified_chat_model_uses_app_llm_and_cache(self):
        transport = _FakeTransport()
        llm = LLM(transport, database=Path(self.temp.name) / "llm.sqlite3")
        chat = UnifiedGatewayChatModel(llm, prompt_name="request_clarifier", prompt_version=1)

        first = chat.invoke([HumanMessage(content="Need a Python dev")])
        second = chat.invoke([HumanMessage(content="Need a Python dev")])
        self.assertEqual(first.content, '{"ok": true}')
        self.assertEqual(second.content, '{"ok": true}')
        self.assertEqual(transport.calls, 1)

    def test_bulk_candidate_messaging_requires_confirm(self):
        backend = MockBackendClient(self.db_path)
        store = PendingActionStore(self.db_path)
        service = ActionService(store, backend, {"draft_candidate_message": DraftCandidateMessage()})
        from app.core.permissions import Role, UserContext
        user = UserContext(user_id="rec-1", role=Role.recruiter)

        outcome = service.prepare(user, "conv-1", "draft_candidate_message", {
            "kind": "rejected",
            "role_title": "Data Analyst",
            "decision_confirmed": True,
            "candidates": [
                {"candidate_id": "c1", "name": "Amina", "cv_language": "fr"},
                {"candidate_id": "c2", "name": "John", "cv_language": "en"},
                {"candidate_id": "c3", "name": "Sami", "cv_language": "fr"},
            ],
        })
        self.assertEqual(outcome.status, "ready")
        self.assertEqual(len(outcome.card.rows), 3)
        # Nothing sent before UI confirm
        self.assertEqual(backend.list_notifications(), [])

        confirmed = service.confirm(user, outcome.card.action_id)
        self.assertEqual(confirmed.status, "executed")
        self.assertEqual(len(backend.list_notifications()), 3)

        # Replay is idempotent
        replay = service.confirm(user, outcome.card.action_id)
        self.assertEqual(replay.status, "executed")
        self.assertEqual(len(backend.list_notifications()), 3)


if __name__ == "__main__":
    unittest.main()
