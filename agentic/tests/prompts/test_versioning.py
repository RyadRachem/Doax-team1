import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from unittest.mock import Mock

import httpx

from app.core.gateway import Gateway
from app.llm import LLM, cache_key, verify_recorded
from app.prompts.loader import DIRECTORY, PromptError, catalog, load_prompt, registry
from scripts.update_prompts_log import OUTPUT, render

NAME = "evidence_extraction"


class VersionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.root = self.folder / "prompts"
        shutil.copytree(DIRECTORY, self.root, ignore=shutil.ignore_patterns("__pycache__"))
        self.database = self.folder / "calls.db"
        self.transport = Mock(provider="synthetic", model="test-model")
        self.transport._complete.return_value = ('{"labels":{}}', 13, 4)
        self.llm = LLM(self.transport, root=self.root, database=self.database, run_id="run-1")

    def call(self, version=1, **changes):
        params = dict(prompt_name=NAME, prompt_version=version, user_input="synthetic-input")
        return self.llm.call(**{**params, **changes})

    def rows(self):
        with closing(sqlite3.connect(self.database)) as db:
            db.row_factory = sqlite3.Row
            return [dict(r) for r in db.execute("SELECT * FROM llm_call_log ORDER BY id")]

    def test_catalog_and_log_current(self):
        verify_recorded()
        self.assertEqual(render(), OUTPUT.read_text(encoding="utf-8"))
        for p in catalog():
            self.assertEqual(p.hash, sha256((DIRECTORY / p.filename).read_bytes()).hexdigest())
            self.assertNotIn("created_date:", p.text)
            self.assertEqual(load_prompt(p.name).version, registry()[p.name])

    def test_local_override_and_default(self):
        active = registry(self.root)
        active[NAME] = 2
        (self.root / "registry.json").write_text(json.dumps(active))
        self.assertEqual(load_prompt(NAME, root=self.root).version, 2)
        self.assertEqual(load_prompt(NAME, 1, root=self.root).version, 1)
        self.assertEqual(load_prompt(NAME, root=self.root).version, 2)
        for bad in [0, -1, True, "1", 999]:
            with self.assertRaises(PromptError):
                self.call(bad)
        with self.assertRaises(PromptError):
            self.call(None)
        with self.assertRaises(TypeError):
            self.llm.call(user_input="missing")

    def test_cache_identity_includes_version_even_if_text_is_identical(self):
        args = dict(prompt_name=NAME, prompt_version=1, model="demo", temperature=0.0,
                    provider="fake", prompt_hash="same", input_hash="same")
        for key, value in (("prompt_version", 2), ("prompt_name", "other"), ("model", "other"),
                           ("temperature", 0.1), ("input_hash", "other"), ("provider", "other")):
            self.assertNotEqual(cache_key(**args), cache_key(**{**args, key: value}))

    def test_logged_cache_across_runs(self):
        first = self.call()
        self.llm = LLM(self.transport, root=self.root, database=self.database, run_id="run-2")
        cached = self.call()
        changed = self.call(2)
        self.assertEqual(first.cache_key, cached.cache_key)
        self.assertNotEqual(first.cache_key, changed.cache_key)
        self.assertEqual(self.transport._complete.call_count, 2)
        rows = self.rows()
        self.assertEqual([r["run_id"] for r in rows], ["run-1", "run-2", "run-2"])
        self.assertEqual([r["cache_hit"] for r in rows], [0, 1, 0])
        self.assertEqual([r["input_tokens"] for r in rows], [13, 0, 13])
        self.assertEqual([r["output_tokens"] for r in rows], [4, 0, 4])
        self.assertTrue(all(r["latency_ms"] >= 0 and r["timestamp"] for r in rows))
        self.assertNotIn("synthetic-input", str(rows))
        self.assertEqual(rows[2]["prompt_hash"], load_prompt(NAME, 2).hash)
        from app.guardrails import MARKER, POLICY
        self.assertEqual(self.transport._complete.call_args.args[0][0]["content"],
                         load_prompt(NAME, 2).text + "\n\n" + POLICY + MARKER)

    def test_used_version_is_immutable_before_cache_lookup(self):
        self.call()
        file = self.root / f"{NAME}.v1.md"
        file.write_bytes(file.read_bytes() + b"\nEdited")
        with self.assertRaisesRegex(PromptError, "Immutable prompt changed"):
            self.call()
        with self.assertRaisesRegex(PromptError, "Immutable prompt changed"):
            render(self.root, register_new=True)
        # A changed pin still conflicts with the log of a prior call.
        pins = self.root / "hashes.json"
        data = json.loads(pins.read_text())
        data[file.name] = sha256(file.read_bytes()).hexdigest()
        pins.write_text(json.dumps(data))
        with self.assertRaisesRegex(PromptError, "Recorded hash differs"):
            verify_recorded(self.database, self.root)
        with self.assertRaisesRegex(PromptError, "Recorded hash differs"):
            self.call()
        self.assertEqual(self.transport._complete.call_count, 1)

    def test_new_version_requires_registration(self):
        old = (self.root / f"{NAME}.v1.md").read_text(encoding="utf-8")
        (self.root / f"{NAME}.v3.md").write_text(old.replace("version: 1", "version: 3"),
                                                 encoding="utf-8", newline="\n")
        with self.assertRaises(PromptError):
            self.call(3)
        self.assertIn("v3", render(self.root, register_new=True))
        self.assertFalse(self.call(3).cache_hit)

    def test_failures_and_invalid_outputs_never_cached(self):
        self.transport._complete.side_effect = TimeoutError("private content")
        with self.assertRaises(TimeoutError):
            self.call()
        self.transport._complete.side_effect = None
        with self.assertRaises(ValueError):
            self.call(validate=Mock(side_effect=ValueError("private content")))
        self.assertFalse(self.call().cache_hit)
        rows = self.rows()
        self.assertEqual([r["error"] for r in rows], ["provider_error", "invalid_reply", None])
        self.assertNotIn("private content", str(rows))

    def test_gateway_usage(self):
        response = dict(choices=[dict(message=dict(content="ok"))],
                        usage=dict(prompt_tokens=7, completion_tokens=1))
        from unittest.mock import patch
        with patch.dict("os.environ", {"LLM_API_KEY": "fake"}, clear=True):
            gateway = Gateway(env_file=self.folder / ".env",
                              transport=httpx.MockTransport(lambda req: httpx.Response(200, json=response)))
            self.llm = LLM(gateway, database=self.database)
            self.call(prompt_name="provider_check", cache=False)
        row, = self.rows()
        self.assertEqual((row["input_tokens"], row["output_tokens"]), (7, 1))
