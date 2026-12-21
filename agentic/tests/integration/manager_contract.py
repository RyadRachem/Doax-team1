"""Run with python -m scripts.demo_manager_review --test in a fresh interpreter."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import httpx
from fastapi.testclient import TestClient

from app.roles.backend import RoleBackend
from app.roles.manager_review import BASE, create_review_app
from scripts.demo_manager_review import FIRST, FIX, example_update, scripted_assistant
from scripts.demo_roles import respond


class ManagerContract(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.updates = [example_update()]
        self.assistant = scripted_assistant(Path(temp.name) / "test.db", self.updates)
        self.outage = False
        self.paths = []
        backend = RoleBackend(transport=httpx.MockTransport(self.forward))
        self.client = self.enterContext(TestClient(create_review_app(self.assistant, backend)))
        self.auth = {"Authorization": "Bearer fictional-token"}

    def forward(self, req):
        self.assertEqual(req.method, "GET")
        self.paths.append(req.url.path)
        if req.url.path == "/auth/me":
            if req.headers["authorization"] == "Bearer second":
                return httpx.Response(200, json=dict(id="usr_other", role="manager", must_change_password=False))
            if req.headers["authorization"] == "Bearer recruiter":
                return httpx.Response(200, json=dict(id="usr_demo", role="recruiter", must_change_password=False))
        if self.outage and req.url.path == "/requests":
            return httpx.Response(503, text="private details")
        return respond(req)

    def start(self):
        response = self.client.post(BASE, json={"message": FIRST}, headers=self.auth)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_review_and_correction(self):
        data = self.start()
        route = "/agent/runs/" + data["run_id"]
        trace = self.client.get(route,headers=self.auth).raise_for_status().json()
        self.assertEqual(trace["role"], "manager")
        self.assertIn("compare_roles", [item["tool"] for item in trace["actions"]])
        self.assertNotIn("fictional-token", str(trace))
        self.assertEqual(self.client.get(route, headers={"Authorization":"Bearer second"}).status_code,404)
        review = data["review"]
        payload = review["request"]["payload"]
        self.assertEqual([s["category"] for s in payload["skills"]], ["must", "must", "nice"])
        self.assertNotIn("manager_id", payload)
        self.assertEqual(review["comparison"]["matches"][0]["status"], "closed")
        self.assertIn("location has changed", data["assistant_message"])
        base = BASE + "/" + data["conversation_id"]
        self.updates.append(dict(headcount=1, location="Alger"))
        corrected = self.client.post(base + "/messages", json={"message": FIX}, headers=self.auth).json()
        self.assertNotEqual(data["run_id"], corrected["run_id"])
        match = corrected["review"]["comparison"]["matches"][0]
        self.assertTrue(match["same_headcount"] and match["location_overlap"])
        self.assertNotIn("location has changed", corrected["assistant_message"])
        messages = self.assistant.store.messages(data["conversation_id"])
        self.assertEqual(len(messages), 4)
        self.assertNotIn("req_1", str(messages))
        self.assertNotIn("fictional-token", str(messages) + str(corrected))
        self.assertEqual(self.client.post(base + "/submit", headers=self.auth).status_code, 404)

    def test_auth_and_ownership_before_history(self):
        spoof = {"X-User-Id": "usr_demo", "X-User-Role": "manager"}
        self.assertEqual(self.client.post(BASE, json={}, headers=spoof).status_code, 401)
        self.assertEqual(self.client.post(BASE, json={}, headers={
            **spoof, "Authorization": "Bearer recruiter"}).status_code, 403)
        data = self.start()
        path = BASE + "/" + data["conversation_id"]
        self.paths.clear()
        other = {**spoof, "Authorization": "Bearer second"}
        self.assertEqual(self.client.get(path + "/review", headers=other).status_code, 404)
        self.assertEqual(self.client.post(path + "/messages", headers=other, json={"message": FIX}).status_code, 404)
        self.assertNotIn("/requests", self.paths)

    def test_collecting_skips_comparison(self):
        self.updates[:] = [dict(job_title="Analyst")]
        data = self.start()
        self.assertIsNone(data["review"])
        response = self.client.get(f"{BASE}/{data['conversation_id']}/review", headers=self.auth)
        self.assertEqual(response.status_code, 409)
        self.assertNotIn("/requests", self.paths)

    def test_failed_comparison_can_be_refreshed_without_replaying_message(self):
        self.outage = True
        data = self.start()
        self.assertEqual(data["review"]["comparison_error"], "backend_unavailable")
        self.assertIsNone(data["review"]["comparison"])
        self.assertNotIn("private details", str(data))
        self.outage = False
        cid = data["conversation_id"]
        refreshed = self.client.get(f"{BASE}/{cid}/review", headers=self.auth).json()
        self.assertEqual(refreshed["review"]["comparison"]["requests_checked"], 2)
        self.assertEqual(len(self.assistant.store.messages(cid)), 2)

    def test_backend_gaps_even_if_chat_enters_review(self):
        self.assistant.max_questions = 0
        self.updates[0].update(reason=None, start_date="March 2027", language="fr")
        data = self.start()
        self.assertIn("Aucun envoi", data["assistant_message"])
        self.assertEqual(data["review"]["request"], {"issues": ["reason", "start_date"], "payload": None})
