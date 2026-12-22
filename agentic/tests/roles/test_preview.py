import unittest

from app.roles.preview import preview_request


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.draft = dict(job_title="Backend Developer", headcount=2, location="Oran",
                          start_date="2027-03-01", reason="workload", department="IT",
                          experience="5 years", responsibilities=["Build APIs", "Maintain services"],
                          skills=[dict(name="Python", category="must_have"),
                                  dict(name="Docker", category="learnable"),
                                  dict(name="SQL", category="nice_to_have")])

    def test_only_supported_fields(self):
        result = preview_request(self.draft)
        self.assertEqual(result.issues, [])
        self.assertEqual(result.payload, dict(
            title="Backend Developer", reason="workload", start_date="2027-03-01",
            positions=[{"location": "Oran", "count": 2}],
            responsibilities="Build APIs\nMaintain services",
            skills=[{"name": "Python", "category": "must"}, {"name": "Docker", "category": "learnable"},
                    {"name": "SQL", "category": "nice"}],
            # Optional backend fields since migration 0015: sent when given, never required.
            department="IT", experience="5 years"))

    def test_never_guesses_values(self):
        for field, value, issue in [
            ("start_date", "2027-02-29", "start_date"),
            ("start_date", "20270301", "start_date"),
            ("start_date", "March", "start_date"),
            ("headcount", 10001, "headcount"),
            ("reason", None, "reason"),
            ("location", "Oran et Alger", "position_allocation"),
            ("responsibilities", ["  "], "responsibilities"),
            ("skills", [dict(name="Python", category="learnable")], "must_have_skill"),
            ("skills", [dict(name="SQL")], "skill_category"),
            ("skills", [dict(name="Écriture", category="must_have"),
                        dict(name=" ecriture ", category="learnable")], "duplicate_skill"),
        ]:
            with self.subTest(field=field, value=value):
                result = preview_request({**self.draft, field: value})
                self.assertIn(issue, result.issues)
                self.assertIsNone(result.payload)
