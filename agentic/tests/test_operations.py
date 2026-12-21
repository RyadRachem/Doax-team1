from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from app.guardrails import Blocked
from app.limits import exclusive, usage
from app.llm import LLM, BudgetExhausted
from app.rag.answers import answer


class Operations(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.provider = Mock(provider="etic",model="dummy")
        self.client = LLM(self.provider,database=Path(temp.name)/"calls.db")
        self.call = SimpleNamespace(tool="search_cvs",question="Who used SQL?")
        self.rows = [dict(application_id="private-id",checks=[dict(skill="SQL",status="met",
                     citation=dict(quotation="private-source",chunk_id="chunk"))])]

    def test_model_order_and_private_sources(self):
        self.provider._complete.return_value = (json.dumps(dict(answer="s0",no_evidence=False,
            citations=[dict(chunk_id="s0",quotation="Professional evidence supports SQL.")])),50,10)
        result = answer(self.call,self.rows,self.client)
        self.assertEqual(result["source"],"model_ordered")
        self.assertNotIn("private-",str(self.provider._complete.call_args))
        self.assertEqual(result["citations"][0]["quotation"],"private-source")
        with patch.dict(os.environ,DOXA_DEMO="1"):
            self.assertEqual(answer(self.call,self.rows,self.client)["source"],"model_ordered")
        self.provider._complete.assert_called_once()
        with closing(sqlite3.connect(self.client.database)) as db:
            self.assertEqual(usage(db),60)

    def test_invented_claim_falls_back(self):
        self.provider._complete.return_value = ('{"answer":"invented"}',13,5)
        result = answer(self.call,self.rows,self.client)
        self.assertEqual(result["source"],"local_fallback")
        self.assertNotIn("invented",result["answer"])

    def test_gaps_and_language(self):
        self.call.tool = "why_not"
        self.call.question = "Pourquoi le SQL ?"
        self.assertEqual(answer(self.call,[])["answer"],"Aucune preuve trouvée.")
        self.rows[0]["checks"] = [dict(skill="SQL",status="missing")]
        def echo(messages,*args,**kwargs):
            data = json.loads(messages[1]["content"].splitlines()[1])
            return json.dumps({"gaps":data["gaps"]}),24,7
        self.provider._complete.side_effect = echo
        result = answer(self.call,self.rows,self.client)
        self.assertEqual(result["source"],"model_ordered")
        self.assertIn("Aucune preuve",result["answer"])

    def test_network_blocks_and_reservations(self):
        def call():
            self.client.call(prompt_name="provider_check",prompt_version=1,user_input="test")
        for flag in ("DOXA_DEMO","DOXA_KILL_SWITCH"):
            with patch.dict(os.environ,{flag:"1"}),self.assertRaises(BudgetExhausted):
                call()
        with patch("app.llm.usage",return_value=22500000),self.assertRaises(BudgetExhausted):
            call()
        self.provider._complete.assert_not_called()
        self.provider._complete.return_value = ("Hello",None,None)
        call()
        with closing(sqlite3.connect(self.client.database)) as db:
            self.assertGreater(usage(db),2048)

    def test_exclusive(self):
        with exclusive("R"):
            with self.assertLogs("doxa.guardrails"),self.assertRaises(Blocked),exclusive("R"):
                self.fail()
        with exclusive("R"):
            pass
