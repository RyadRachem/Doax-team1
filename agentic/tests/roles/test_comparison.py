import unittest
from types import SimpleNamespace

import httpx

from app.roles.backend import BackendError, RoleBackend
from app.roles.comparison import compare_roles
from scripts.demo_roles import example


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.identity = dict(id="usr_demo", role="manager", must_change_password=False)
        self.rows = [example()]
        self.paths = []
        self.postings = {}
        self.user = SimpleNamespace(user_id="usr_demo", token="test-token")
        self.draft = dict(job_title="Backend Developer", location="Oran", headcount=2,
                          responsibilities=["Build Python APIs for payment services"],
                          skills=[dict(name="SQL", category="must_have"), dict(name="Docker")])

    def route(self, request):
        self.assertEqual(request.method, "GET")
        self.assertEqual(request.headers["authorization"], "Bearer test-token")
        path = request.url.path
        self.paths.append(path)
        if path == "/auth/me":
            return httpx.Response(200, json=self.identity)
        if path == "/requests":
            page = int(request.url.params["page"])
            self.assertEqual(request.url.params["page_size"], "100")
            items = self.rows[(page-1)*100:page*100]
            return httpx.Response(200, json=dict(items=items, total=len(self.rows), page=page, page_size=100))
        if path in self.postings:
            return httpx.Response(200, json=self.postings[path])
        return httpx.Response(404)

    def run_tool(self, **kwargs):
        backend = RoleBackend(transport=httpx.MockTransport(self.route))
        return compare_roles(self.draft, self.user, backend, **kwargs)

    def test_diff_and_historical_status(self):
        result = self.run_tool()
        item, = result.matches
        self.assertEqual((item.status, item.similarity), ("closed", "same_title"))
        self.assertEqual(item.shared_skills, ["SQL"])
        self.assertEqual(item.missing_skills, ["Docker"])
        self.assertEqual(item.other_skills, ["Python"])
        self.assertEqual(item.priority_changes, ["SQL: nice -> must"])
        self.assertFalse(item.location_overlap)
        self.assertFalse(item.same_headcount)
        self.assertTrue(item.template_candidate)
        for private in ("test-token", "Demo Manager", "usr_demo"):
            self.assertNotIn(private, result.model_dump_json())

    def test_title_variants_and_responsibilities(self):
        self.rows = [example(title="Front-end Developer"), example(2, title="Payment Specialist"),
                     example(3, title="Senior Back End Developer"),
                     example(4, title=None, responsibilities=None, status="draft", stage=1)]
        self.assertEqual([(m.request_id, m.similarity) for m in self.run_tool().matches],
                         [("req_3", "related_title"), ("req_2", "related_duties")])

    def test_multicity_and_exact_skill_names(self):
        self.draft.update(job_title="Ingénieur backend", skills=[dict(name="Java")])
        self.rows = [example(title="Ingenieur Back-end",
                             positions=[dict(location="Alger", count=1), dict(location="Oran", count=1)],
                             skills=[dict(name="JavaScript", category="must", level=None, years=1)])]
        item, = self.run_tool().matches
        self.assertTrue(item.location_overlap)
        self.assertTrue(item.same_headcount)
        self.assertFalse(item.shared_skills)

    def test_posting_only_match(self):
        self.rows = [example(title="Different title", responsibilities=None)]
        self.postings["/requests/req_1/posting"] = dict(
            request_id="req_1", title="Backend Developer", status="approved", responsibilities=None)
        item, = self.run_tool().matches
        self.assertEqual(item.basis, "posting")
        self.postings["/requests/req_1/posting"]["request_id"] = "req_2"
        with self.assertRaisesRegex(BackendError, "unexpected_response"):
            self.run_tool()

    def test_pagination_excludes_self_and_discloses_posting_limit(self):
        self.rows = [example(i) for i in range(102)]
        report = self.run_tool(current_id="req_1")
        self.assertEqual(self.paths.count("/requests"), 2)
        self.assertEqual(report.requests_checked, 101)
        self.assertEqual(report.unchecked_postings, 91)
        self.assertNotIn("req_1", [m.request_id for m in report.matches])
        self.assertEqual(len(self.paths), 13)

    def test_inconsistent_page_and_cross_owner_fail_closed(self):
        self.rows = [example(), example()]
        with self.assertRaisesRegex(BackendError, "inconsistent_page"):
            self.run_tool()
        self.rows = [example(manager={"id": "usr_other"})]
        with self.assertRaisesRegex(BackendError, "forbidden"):
            self.run_tool()

    def test_only_verified_manager_can_compare(self):
        for change in (dict(role="hr"), dict(must_change_password=True), dict(id="usr_other")):
            with self.subTest(change=change):
                self.identity = {**self.identity, **change}
                with self.assertRaisesRegex(BackendError, "forbidden"):
                    self.run_tool()
                self.identity = dict(id="usr_demo", role="manager", must_change_password=False)
        self.assertNotIn("/requests", self.paths)
        self.user.token = None
        with self.assertRaisesRegex(BackendError, "unauthenticated"):
            self.run_tool()

    def test_backend_failures_do_not_turn_into_no_matches(self):
        for status, expected in [(401, "unauthenticated"), (403, "forbidden"), (429, "rate_limited"),
                                 (302, "backend_unavailable"), (500, "backend_unavailable"),
                                 (200, "unexpected_response")]:
            with self.subTest(status=status):
                backend = RoleBackend(transport=httpx.MockTransport(
                    lambda req: httpx.Response(status, text="private error details")))
                with self.assertRaises(BackendError) as raised:
                    compare_roles(self.draft, self.user, backend)
                self.assertEqual(str(raised.exception), expected)
        with self.assertRaises(ValueError):
            RoleBackend("http://remote.example.invalid")
