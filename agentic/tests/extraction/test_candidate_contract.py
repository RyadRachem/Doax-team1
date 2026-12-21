import json
import unittest

from pydantic import ValidationError

from app.schemas.candidate import CandidateImport, CandidateProfile
from scripts.export_contract import DESTINATION, MODELS, schema_for


def load(name):
    return json.loads((DESTINATION / name).read_text(encoding="utf-8"))


class ContractTests(unittest.TestCase):
    def test_shared_examples_and_schema_versions(self):
        for name, model in MODELS.items():
            with self.subTest(name=name):
                model.model_validate(load(f"{name}.example.json"))
                self.assertEqual(load(f"{name}.schema.json"), schema_for(model))

    def test_extract_before_mapping_but_require_ids_for_import(self):
        data = load("request.example.json")
        profile = CandidateProfile(skills=["Python"])
        self.assertIsNone(profile.estimated_experience_months)
        for key in ("document_id", "application_id"):
            with self.subTest(key=key), self.assertRaises(ValidationError):
                CandidateImport.model_validate({k: v for k, v in data.items() if k != key})

    def test_reject_unexpected_contact_attributes(self):
        with self.assertRaises(ValidationError):
            CandidateProfile(contact={"birth_date": "1990-01-01"})

    def test_invalid_evidence(self):
        for key, value in (("page", 0), ("confidence", 1.1), ("quotation", "   "),
                           ("evidence_type", "assumed")):
            data = load("request.example.json")
            data["profile"]["skill_evidence"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValidationError):
                CandidateImport.model_validate(data)

    def test_quotes_match_original_page(self):
        profile = CandidateImport.model_validate(load("request.example.json")).profile
        pages = ["Création de tableaux de bord Power BI pour la banque.",
                 "Projet universitaire : analyse de ventes en SQL."]
        profile.verify_quotes(pages)
        for invalid in (pages[::-1], pages[:1], ["Power BI", pages[1]]):
            with self.assertRaises(ValueError):
                profile.verify_quotes(invalid)
