import unittest

import pymupdf

from app.extraction.pipeline import PrivateDocument, parse
from app.extraction.profile import extract_profile
from app.extraction.sections import Section, split_sections


def extract(*pages):
    return extract_profile(PrivateDocument(list(pages), split_sections(list(pages)), "fr", []))


class EvidenceTests(unittest.TestCase):
    def test_same_skill_four_contexts(self):
        profile = extract(
            "Skills: Power BI\nTraining\nTwo-day Power BI course",
            "Projets universitaires\nDashboard Power BI\n"
            "Expérience professionnelle\nCréation de rapports avec Power BI",
        )
        self.assertEqual([(e.skill, e.evidence_type, e.page) for e in profile.skill_evidence], [
            ("Power BI", "mentioned_only", 1),
            ("Power BI", "training_only", 1),
            ("Power BI", "academic_project", 2),
            ("Power BI", "professional_project", 2),
        ])

    def test_pdf_spacing_and_blank_lines_preserved(self):
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((40, 50), "Skills: Power    BI")
            doc = parse(pdf.tobytes())
        item, = extract_profile(doc).skill_evidence
        self.assertEqual(item.skill, "Power BI")
        self.assertIn(item.quotation, doc.raw_pages[0])
        raw = "  Skills: Power   ·   BI  "
        item, = extract("\n\n" + raw).skill_evidence
        self.assertEqual(item.quotation, raw.strip())
        self.assertEqual(item.chunk_id, "p1-l3")

    def test_separate_clauses_and_ambiguous_claims(self):
        profile = extract("Experience\nUsed Python; completed a SQL course\n"
                          "Never used Docker\nJava required\nGit")
        self.assertEqual({e.skill: e.evidence_type for e in profile.skill_evidence}, {
            "Python": "professional_project", "SQL": "training_only",
            "Docker": "mentioned_only", "Java": "mentioned_only", "Git": "mentioned_only",
        })

    def test_duration_belongs_to_its_skill_only(self):
        p = extract("Skills: Python (6 mois), SQL")
        self.assertEqual([(e.skill, e.duration_months) for e in p.skill_evidence],
                         [("Python", 6), ("SQL", None)])

    def test_skip_private_lines_and_unrelated_words(self):
        p = extract("Experience\nCréation du tableau mensuel\nCreated a word game\n"
                    "Built dashboards with SQL contact@example.org\n"
                    "Skills\nGit, phone: +213 555 00 00 00\n"
                    "Oran, Algeria 2019 – 2020\nInterests\nPython")
        self.assertEqual(p.technologies, [])
        self.assertEqual(p.skills, [])
        self.assertEqual(p.skill_evidence, [])

    def test_no_quote_without_provenance(self):
        p = extract_profile(PrivateDocument(["Python"], [Section(1, "skills", "Python")], "en", []))
        self.assertIn("unverified_evidence", p.quality_flags)
        self.assertEqual(p.skill_evidence, [])

    def test_tampered_source_is_rejected(self):
        doc = PrivateDocument(["Skills: SQL"], split_sections(["Skills: Python"]), "en", [])
        with self.assertRaisesRegex(ValueError, "source page"):
            extract_profile(doc)

    def test_specific_tool_names(self):
        p = extract("Skills: MySQL, JavaScript, React Native, Nest JS, Tableau, Word")
        self.assertCountEqual(p.technologies, ["MySQL", "JavaScript", "React Native",
                                               "NestJS", "Tableau", "Word"])

    def test_language_section_ends_at_personal_skills_heading(self):
        p = extract("Langues\nAnglais · francais\nQualités personnelles\n• communication, gestion du temps")
        self.assertEqual(p.languages, ["Anglais", "francais"])
        self.assertEqual(p.skills, ["communication", "gestion du temps"])
        self.assertEqual([e.evidence_type for e in p.skill_evidence], ["mentioned_only"] * 2)
