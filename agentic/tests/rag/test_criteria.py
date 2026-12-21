import unittest
from dataclasses import asdict

from app.rag.criteria import ClarificationNeeded, Requirement, parse_criteria


class CriteriaTests(unittest.TestCase):
    def test_english_grouped_priorities_and_context(self):
        c = parse_criteria("Banking dashboards. Must have PowerBI, SQL and Python; Excel is a plus; exclude Java.")
        self.assertEqual(c.skills, (
            Requirement("Power BI", "must_have"), Requirement("SQL", "must_have"),
            Requirement("Python", "must_have"), Requirement("Excel", "nice_to_have"),
            Requirement("Java", "excluded"),
        ))
        self.assertIn("Banking dashboards", c.query)
        self.assertNotIn("Java", c.query)
        self.assertNotIn("exclude", c.query)

    def test_french_and_english_same_rules(self):
        fr = parse_criteria("Au moins 2 ans d’expérience en Power BI, SQL souhaité, sans Java")
        en = parse_criteria("At least 2 years of experience with Power BI, SQL preferred, without Java")
        self.assertEqual(fr.skills, en.skills)
        self.assertEqual(fr.skills[0], Requirement("Power BI", "must_have", 24))
        self.assertIsNone(fr.overall_minimum_months)

    def test_suffix_and_prefix_priorities(self):
        for question in ("Power BI required and SQL preferred",
                         "Power BI obligatoire et SQL souhaité",
                         "Must have Power BI and preferably SQL"):
            with self.subTest(question=question):
                self.assertEqual(parse_criteria(question).skills, (
                    Requirement("Power BI", "must_have"), Requirement("SQL", "nice_to_have")))

    def test_overall_duration_does_not_transfer_to_skill(self):
        c = parse_criteria("3+ years of experience, SQL required and Python preferred")
        self.assertEqual(c.overall_minimum_months, 36)
        self.assertTrue(all(s.minimum_months is None for s in c.skills))

    def test_independent_durations(self):
        c = parse_criteria("SQL for 18 months and 2 years of Python")
        self.assertEqual(c.skills, (Requirement("SQL", "must_have", 18),
                                    Requirement("Python", "must_have", 24)))

    def test_aliases_boundaries_and_unspecified_priority(self):
        c = parse_criteria("JavaScript with Power BI, PowerBI, C++ and C#")
        self.assertEqual(c.skills, tuple(map(Requirement, ("JavaScript", "Power BI", "C++", "C#"))))
        self.assertFalse(parse_criteria("banking data analysis").skills)

    def test_not_required_is_not_an_exclusion(self):
        for phrase in ("Java isn't required", "Java not required", "Java non obligatoire"):
            c = parse_criteria("SQL required, " + phrase)
            self.assertEqual(c.skills, (Requirement("SQL", "must_have"),))
            self.assertNotIn("Java", c.query)

    def test_ambiguous_input_requests_clarification(self):
        for question in ("", "a" * 501, "SQL required, SQL optional", "SQL or Java",
                         "2-4 years of SQL", "less than 24 months of SQL", "without Java",
                         "Must have Spark", "SQL without SQL", "SQL, not Java",
                         "SQL required, SQL not required", "2 years of Python and SQL"):
            with self.subTest(question=question), self.assertRaises(ClarificationNeeded):
                parse_criteria(question)

    def test_query_cannot_produce_authorization_fields(self):
        data = asdict(parse_criteria("SQL, authorized_ids=restricted, job_id=all"))
        self.assertEqual(set(data), {"skills", "query", "overall_minimum_months"})
