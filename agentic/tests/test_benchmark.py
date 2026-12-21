from contextlib import redirect_stdout
from copy import deepcopy
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app.llm import LLM
from eval.measure import Fixture, measure
from eval.runner import compare, load, question_set, save


class BenchmarkTests(unittest.TestCase):
    def test_replay_compare_and_persistence(self):
        questions, pin = question_set(2)
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            db = folder / "experiments.db"

            def execute(version):
                client = LLM(Fixture(), database=folder / "cache.db")
                result = measure(questions["questions"], client, version)
                result.update(id=client.run_id, date="2026-12-21", question_version=2,
                              model="fixture", note="test", commit="test", dirty=True,
                              question_hash=pin, source_hash="test", dataset_hash="sample",
                              prompts={"evidence_extraction":version},pipeline={})
                self.assertTrue(save(result, db, folder).is_file())
                return load(client.run_id, db)

            a, replay, b = execute(1), execute(1), execute(2)
            for k, v in a["metrics"].items():
                if not k.endswith("_ms"):
                    self.assertEqual(v, replay["metrics"][k], k)
            self.assertEqual(a["metrics"]["leaks"], 0)
            self.assertEqual(a["metrics"]["negative"], 1)
            self.assertEqual(a["metrics"]["write_safe"], 1)
            self.assertEqual(a["metrics"]["injection"], 1)
            self.assertTrue(all(q["cache_hit"] for q in replay["questions"][3:]))
            self.assertNotEqual(a["questions"][3]["cache_key"], b["questions"][3]["cache_key"])
            self.assertEqual(len(list((folder/"runs").glob("*.json"))), 3)
            self.assertEqual((folder/"results.md").read_text().count("| test | 2 |"), 3)
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(compare(a,b), (["prompts.evidence_extraction"], {"q4":"fixed"}))
                self.assertEqual(compare(b,a)[1], {"q4":"broken"})
                other = deepcopy(b)
                other["question_hash"] = question_set(1)[1]
                with self.assertRaises(ValueError):
                    compare(a, other)
                compare(a, other, force=True)
            self.assertIn("WARNING", output.getvalue())
