import json
import tempfile
import unittest
from pathlib import Path

import pymupdf

from app.extraction.pipeline import PrivateDocument
from app.extraction.profile import extract_profile
from app.extraction.sections import split_sections
from scripts.extract_profiles import review


def extract(text):
    return extract_profile(PrivateDocument([text], split_sections([text]), "en", []))


class ProfileTests(unittest.TestCase):
    def test_french_internship_and_academic_project(self):
        p = extract("""Demo Candidate
Stagiaire | Oran, Algérie
Expériences professionnelles
Stage en trésorerie Avril – Juin 2024
Banque Exemple — Oran, Algérie
• Préparer des tableaux Power BI
Projets universitaires
Inventaire Janvier 2024
Formation
Licence en gestion 2021 – 2024
Université Exemple
Compétences
Power · BI, SQL, SQL
Langues
Français · Anglais""")
        self.assertEqual(p.contact.city, "Oran")
        job, = p.experiences
        self.assertEqual((job.kind, job.start, job.end), ("internship", "2024-04", "2024-06"))
        self.assertEqual(job.organization, "Banque Exemple")
        self.assertEqual(job.technologies, ["Power BI"])
        self.assertEqual(p.skills, ["Power BI", "SQL"])
        self.assertEqual(p.languages, ["Français", "Anglais"])
        self.assertEqual(p.projects[0].kind, "academic")
        self.assertEqual(p.education[0].institution, "Université Exemple")
        self.assertIsNone(p.education[0].graduation_year)

    def test_english_dates_and_unknowns(self):
        p = extract("""Work Experience
Backend Developer 08/2021 – Present
(Freelance)
• Built services using FastAPI
Data Analyst Mar. 2019 - May 2020
Education
State Engineer in Computer Science 2021 - Present
Skills: MySQL, JavaScript""")
        a, b = p.experiences
        self.assertEqual((a.start, a.end, a.kind), ("2021-08", "present", "freelance"))
        self.assertEqual((b.start, b.end), ("2019-03", "2020-05"))
        self.assertIsNone(p.estimated_experience_months)
        self.assertIsNone(p.stated_seniority)
        self.assertNotIn("SQL", p.technologies)
        self.assertNotIn("Java", p.technologies)
        self.assertIsNone(p.education[0].graduation_year)
        self.assertIn("Present", p.education[0].qualification)

    def test_reversed_dates(self):
        p = extract("Experience\nDeveloper 2024-07 - 2023-08")
        self.assertIn("ambiguous_dates", p.quality_flags)
        self.assertIsNone(p.experiences[0].start)

    def test_sensitive_lines_and_unknown_fields(self):
        p = extract("Skills\nPython\nNationality: Example\nAge: 25\nGender: Female")
        self.assertEqual(p.skills, ["Python"])
        self.assertIsNone(p.contact)
        self.assertEqual([(item.skill, item.quotation, item.evidence_type) for item in p.skill_evidence],
                         [("Python", "Python", "mentioned_only")])
        self.assertEqual(p.education, [])

    def test_batch_summary_and_single_preview(self):
        with tempfile.TemporaryDirectory() as folder:
            good = Path(folder, "private.pdf")
            bad = Path(folder, "bad.pdf")
            bad.write_bytes(b"invalid")
            with pymupdf.open() as pdf:
                pdf.new_page().insert_text((30, 50), "Demo Candidate\ndemo@example.org\nSkills: Python")
                pdf.save(good)
            report = review([bad, good])
            self.assertEqual(report["parsed"], 1)
            self.assertEqual(report["failures"][0]["file_number"], 1)
            self.assertNotIn("demo@example.org", json.dumps(report))
            preview = review([good], 1)["profile"]
            self.assertNotIn("contact", preview)
            self.assertEqual(preview["skills"], ["Python"])
