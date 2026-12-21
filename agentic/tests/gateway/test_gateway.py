import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from app.llm import LLM
from app.prompts.loader import load_prompt
from app.core.gateway import Gateway, GatewayError
from app.extraction.review import ReviewSession, gateway_reviewer


class GatewayTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.env = Path(temp.name) / ".env"
        self.env.write_text("LLM_API_KEY=synthetic-test-token\nGROQ_API_KEY=wrong-provider\n")
        self.messages = [{"role": "user", "content": "Hello!"}]
        self.requests = []
        self.response = httpx.Response(200, json={"choices": [{"message": {
            "role": "assistant", "content": "<think>ignore</think> Hello!"}, "finish_reason": "stop"}]})

    def handle(self, request):
        self.requests.append(request)
        if isinstance(self.response, Exception):
            raise self.response
        return self.response

    def gateway(self):
        return Gateway(env_file=self.env, transport=httpx.MockTransport(self.handle))

    def send(self):
        return LLM(self.gateway(), database=self.env.with_suffix(".db")).call(
            prompt_name="provider_check", prompt_version=1, user_input="Hello!", cache=False).text

    def assert_error(self, code):
        with self.assertRaises(GatewayError) as caught:
            self.send()
        self.assertEqual(caught.exception.code, code)
        self.assertNotIn("synthetic-test-token", str(caught.exception))

    def test_contract_and_parsing(self):
        self.assertEqual(self.send(), "Hello!")
        req, = self.requests
        self.assertEqual(str(req.url), "https://ai-gateway.etic-club.com/v1/chat/completions")
        self.assertEqual(req.method, "POST")
        self.assertEqual(req.headers["authorization"], "Bearer synthetic-test-token")
        self.assertEqual(req.headers["content-type"], "application/json")
        self.assertEqual(json.loads(req.content), {"model": "ai-grid/Qwen/Qwen4-35B-A3B",
                                                  "temperature": 0.0, "max_tokens": 2048,
                                                  "messages": [{"role": "system", "content": load_prompt("provider_check", 1).text},
                                                               *self.messages]})

    def test_missing_key_never_uses_groq(self):
        self.env.write_text("GROQ_API_KEY=wrong-provider\n")
        self.assert_error("configuration")
        self.assertFalse(self.requests)

    def test_destination_and_provider_isolation(self):
        for name, value in [("LLM_PROVIDER", "groq"), ("LLM_BASE_URL", "https://other.invalid/v1"),
                            ("LLM_MODEL", "other-model"), ("LLM_API_KEY", "Bearer bad")]:
            with self.subTest(name=name), patch.dict(os.environ, {name: value}):
                self.assert_error("configuration")
        self.assertFalse(self.requests)

    def test_status_codes_and_no_raw_error_body(self):
        for status, code in [(401, "authentication"), (403, "authentication"), (402, "quota"),
                             (408, "timeout"), (429, "rate_limit"), (500, "http_error")]:
            with self.subTest(status=status):
                self.response = httpx.Response(status, text="synthetic-test-token")
                self.assert_error(code)

    def test_quota_stops_further_calls(self):
        self.response = httpx.Response(429, json={"error": {"code": "insufficient_quota"}})
        session = ReviewSession(gateway_reviewer(self.gateway(), database=self.env.with_suffix(".db")), max_calls=3)
        for _ in range(2):
            result = session.resolve("projects", ["action", "s0"], 1,
                                     ["academic_project", "professional_project"], "p1-l1")
            self.assertEqual(result, ["mentioned_only"])
        self.assertEqual(session.counts["quota"], 1)
        self.assertEqual(len(self.requests), 1)

    def test_connection_failures(self):
        for exc, code in [(httpx.ConnectError, "connection"), (httpx.ReadTimeout, "timeout")]:
            with self.subTest(code=code):
                self.response = exc("synthetic-test-token")
                self.assert_error(code)

    def test_bad_responses_and_truncated_answers(self):
        for body in ("bad json", "{}", '{"choices":[]}', '{"choices":[{"message":{"content":null}}]}',
                     '{"choices":[{"message":{"content":"<think>unfinished"}}]}',
                     '{"choices":[{"message":{"content":"synthetic-test-token"}}]}'):
            self.response = httpx.Response(200, text=body)
            self.assert_error("invalid_response")
        self.response = httpx.Response(200, json={"choices": [
            {"finish_reason": "length", "message": {"content": "partial"}}]})
        self.assert_error("incomplete")

    def test_refuse_redirects(self):
        self.response = httpx.Response(307, headers={"location": "https://other.invalid/"})
        self.assert_error("http_error")
        self.assertEqual(len(self.requests), 1)

    def test_validated_anonymous_evidence_path(self):
        answer = json.dumps({"labels": {"s0": "academic_project"}})
        self.response = httpx.Response(200, json={"choices": [{"message": {"content": answer}}]})
        session = ReviewSession(gateway_reviewer(self.gateway(), database=self.env.with_suffix(".db")), 1)
        result = session.resolve("academic_projects", ["work", "s0"], 1,
                                 ["professional_project", "academic_project"], "p1-l1")
        self.assertEqual(result, ["academic_project"])
        body = json.loads(self.requests[0].content)
        self.assertEqual([m["role"] for m in body["messages"]], ["system", "user"])
        self.assertNotIn("p1-l1", body["messages"][1]["content"])
