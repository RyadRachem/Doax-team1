from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from app.audit import Audit, CURRENT
from app.ingestion.service import Intake
from app.ingestion.triggers import Triggers
from app.llm import LLM
from app.mock_backend.history import Backend
from tests.ingestion.test_intake import Encoder, pdf


class AuditTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.actor = SimpleNamespace(id="hr1",role="recruiter")
        self.other = SimpleNamespace(id="hr2",role="recruiter")
        self.backend = Backend(self.root)
        self.audit = Audit(self.backend.path)

    def test_confirmed_cv_survives_restart_and_tracks_actual_prompt(self):
        transport = Mock(provider="fixture", model="fictional-model")
        transport._complete.return_value = ('{"technologies":["Python"]}', 20, 4)
        intake = Intake(Encoder(), root=self.root, llm=LLM(transport,database=self.root/"llm.db"), budget=50000)
        pdf(self.root/"cv.pdf")
        proposal = Triggers(intake,self.root).request_cv_ingestion(
            self.actor,"cv.pdf","Index this CV for user@example.test Bearer do-not-save")
        triggers = Triggers(intake,self.root)
        key = proposal["pending_action_id"]
        before = triggers.audit.trace(self.actor,proposal["run_id"])
        self.assertEqual(before["status"], "pending")
        self.assertFalse(before["changed_versions"])
        self.assertNotIn("do-not-save",str(before))
        self.assertNotIn("user@example.test",str(before))
        with self.assertRaises(PermissionError):
            triggers.confirm(self.other,key)
        row, = triggers.confirm(self.actor,key)
        self.assertEqual(row["run_id"], proposal["run_id"])
        trace = triggers.audit.trace(self.actor,row["run_id"])
        prompt, = [a for a in trace["actions"] if a["prompt_name"]]
        self.assertEqual((prompt["prompt_name"],prompt["prompt_version"]),("cv_profile_extraction",1))
        self.assertEqual((trace["tokens"],trace["model"]),(24,"fictional-model"))
        self.assertEqual(trace["changed_versions"][0]["confirmed_by"],"hr1")
        again = triggers.request_cv_ingestion(self.actor,"cv.pdf")
        triggers.confirm(self.actor,again["pending_action_id"])
        duplicate = triggers.audit.trace(self.actor,again["run_id"])
        self.assertEqual((duplicate["tokens"],duplicate["changed_versions"]),(0,[]))

    def test_cancelled_by_expiry_and_access_scope(self):
        run = self.audit.start(self.actor, "change", pending=("test",{}))
        for other in (self.other, SimpleNamespace(id="hr1",role="manager")):
            with self.assertRaises(LookupError):
                self.audit.trace(other,run.id)
        with self.assertRaises(PermissionError):
            self.audit.claim(self.actor,run.key,"another")
        with patch("app.audit.time",return_value=9999999999):
            with self.assertRaises(ValueError):
                self.audit.claim(self.actor,run.key,"test")
        self.assertEqual(self.audit.trace(self.actor,run.id)["status"],"expired")

    def test_atomic_claim(self):
        run = self.audit.start(self.actor,"change",pending=("test",{}))
        def attempt(_):
            try:
                self.audit.claim(self.actor,run.key,"test")
                return 1
            except PermissionError:
                return 0
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(attempt, range(4))),1)

    def test_failed_write_rolls_back_and_never_logs_exception_text(self):
        run = self.audit.start(self.actor,"change",pending=("posting",{}))
        run, _ = self.audit.claim(self.actor,run.key,"posting")
        with self.assertRaisesRegex(RuntimeError,"private"):
            with run.execute("revise_posting",{"id":"R1"}):
                with patch.object(run,"changed",side_effect=RuntimeError("private details")):
                    self.backend.publish("posting","R1","Draft","hr1")
        with self.backend.transaction() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM revisions").fetchone()[0],0)
        trace = self.audit.trace(self.actor,run.id)
        self.assertEqual((trace["status"],trace["confirmation_status"]),("failed","confirmed"))
        self.assertNotIn("private details",str(trace))
        self.assertIsNone(CURRENT.get())

    def test_unconfirmed_run_cannot_write(self):
        run = self.audit.start(self.actor,"read")
        with self.assertRaises(PermissionError):
            with run.execute("read",{}):
                self.backend.publish("posting","R1","Draft","hr1")
        self.assertFalse(self.audit.trace(self.actor,run.id)["changed_versions"])
