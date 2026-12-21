"""HttpBackendClient against the backend's own schemas (repo folder backend/).

A fake backend (httpx.MockTransport) answers with payloads that the backend's Pydantic *Out* models
accept, and every body the client sends is validated with the backend's *In* models. If Takwa renames
a field, these tests fail here instead of in the demo. No database, no network.
"""
import ast
import json
import re
import runpy
import sys
import types
from datetime import datetime
from pathlib import Path
from typing import Literal

import httpx
import pytest
from pydantic import BaseModel

from app.core.exceptions import (
    AuthenticationError,
    BackendUnavailableError,
    InvalidStateError,
    NotFoundError,
    PermissionDeniedError,
    StaleDataError,
)
from app.core.permissions import Role, UserContext
from app.schemas.recruitment import RecruitmentDraft, SkillCategory, SkillRequirement, SubmittedRequest, HRBriefing, HRReview
from app.schemas.scheduling import AssessorSeat, Interview, Unavailability
from app.tools.backend_http import HttpBackendClient, content_sha256

MODULES = Path(__file__).resolve().parents[3] / "backend" / "app" / "modules"
EVAL = UserContext(user_id="usr_eval", role=Role.internal_evaluator, token="t-eval")
ASSESSOR = UserContext(user_id="usr_mehdi", role=Role.assessor, token="t-asr")
MANAGER = UserContext(user_id="usr_mgr", role=Role.manager, token="t-mgr")


def _from_source(path: Path, names: set[str], ns: dict | None = None) -> dict:
    """Run only the top-level assignments, functions and classes called `names` from a backend file, so a
    schema can be loaded without the backend's database models. Values stay those of the backend source."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    keep = [n for n in tree.body
            if (isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in names)
            or (isinstance(n, ast.Assign) and any(getattr(t, "id", None) in names for t in n.targets))]
    ns = dict(ns or {})
    exec(compile(ast.Module(body=keep, type_ignores=[]), str(path), "exec"), ns)
    return ns


def _stub(name: str, values: dict) -> types.ModuleType:
    module = types.ModuleType(name)
    module.__dict__.update(values)
    return module


@pytest.fixture(scope="module")
def schemas():
    if not MODULES.exists():
        pytest.skip("Requires the backend folder of the repository")
    app_dir = MODULES.parent
    # The backend schema files import a few backend helpers and constants: lend them for this load only.
    stubs = {
        "app.core.text": _stub("app.core.text", runpy.run_path(str(app_dir / "core" / "text.py"))),
        "app.models.candidate": _stub("app.models.candidate", _from_source(
            app_dir / "models" / "candidate.py", {"CLASSIFICATIONS"})),
        "app.models.decision": _stub("app.models.decision", _from_source(
            app_dir / "models" / "decision.py", {"OPINION_VALUES", "DECISION_KINDS"})),
        "app.modules.gestion_rh.schemas": _stub("app.modules.gestion_rh.schemas", _from_source(
            MODULES / "gestion_rh" / "schemas.py", {"_clean_email"}, {"re": re})),
    }
    saved = {name: sys.modules.get(name) for name in stubs}
    sys.modules.update(stubs)
    try:
        loaded = {}
        for name in ("gestion_evaluateur_interne", "gestion_manager", "gestion_assesseurs", "gestion_auth"):
            loaded.update(runpy.run_path(str(MODULES / name / "schemas.py")))
        # Applications and decisions reuse names (ApplicationOut, CriterionOut): keep them apart.
        for name, value in runpy.run_path(str(MODULES / "gestion_candidatures" / "schemas.py")).items():
            loaded["candidatures." + name] = value
        access = _from_source(MODULES / "gestion_decision" / "agent_router.py", {"Stage", "Tool", "AgentAccessOut"},
                              {"Literal": Literal, "BaseModel": BaseModel})
        loaded["AgentAccessOut"] = access["AgentAccessOut"]
        return loaded
    finally:
        for name, module in saved.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module


def assessor_row(aid="usr_mehdi", name="Mehdi Demo", skill=("skl_arch", "Architecture"), status="active"):
    return dict(assignment_id=f"asg_{aid}", skill_id=skill[0], skill_label=skill[1], assessor_id=aid,
                assessor_name=name, assessor_role="assessor", status=status, response="accepted",
                withdrawal_reason=None, withdrawn_at=None)


def interview_row(iid="int_1", status="confirmed", starts="2032-06-10T08:00:00Z", ends="2032-06-10T09:00:00Z",
                  assessors=None, version=2):
    return dict(id=iid, application_id="app_1", candidate=dict(id="cand_1", full_name="Candidat Test"),
                cv_language="en", email_language="en", request_id="req_1", job_title="Développeur Java",
                type="technical", status=status, starts_at=starts, ends_at=ends, duration_minutes=60,
                location="Salle 2", preparation="Relire Spring", confirmed_at="2032-06-01T10:00:00Z",
                assessors=assessors or [assessor_row()], evaluations_submitted=0, evaluations_expected=1,
                version=version)


def request_row(rid="req_1", status="approved", title="Développeur Java", version=1, manager="usr_mgr"):
    return dict(id=rid, manager=dict(id=manager, full_name="Manager Test"), title=title, reason="Départ",
                reason_details=None, start_date="2033-01-15", responsibilities="Concevoir des API\nRevue de code",
                languages=[], tools=[], positions=[dict(location="Alger", count=2)],
                skills=[dict(name="Java", category="must", level=None, years=None)], status=status, stage=4,
                rejection_code=None, rejection_text=None, version=version,
                created_at="2032-05-01T10:00:00Z", updated_at="2032-05-02T10:00:00Z")


def page(items):
    return dict(items=items, page=1, page_size=100, total=len(items))


class FakeBackend:
    """Routes (method, path) to canned answers; records every call."""

    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        self.calls.append((request.method, request.url.path, dict(request.url.params), body,
                           dict(request.headers)))
        answer = self.routes.get((request.method, request.url.path))
        if answer is None:
            return httpx.Response(404, json=dict(code="not_found", message="Not found", details=[]))
        status, payload = answer(body) if callable(answer) else answer
        return httpx.Response(status, json=payload)

    def client(self):
        return HttpBackendClient("http://backend.test", transport=httpx.MockTransport(self))

    def sent(self, method, path):
        return [c for c in self.calls if c[0] == method and c[1] == path]


# ---- reads ----

def test_interviews_assessors_and_scope(schemas):
    ivs = page([interview_row(), interview_row("int_2", status="to_reschedule",
                                               assessors=[assessor_row(status="withdrawn")])])
    assessors = page([dict(id="usr_mehdi", full_name="Mehdi Demo", interviews_this_week=1, upcoming_interviews=2,
                           skills=[dict(skill_id="skl_arch", label="Architecture", level=4)], availabilities=[])])
    schemas["InterviewPage"].model_validate(ivs)
    schemas["AssessorPage"].model_validate(assessors)
    schemas["RequestPage"].model_validate(page([request_row()]))
    fake = FakeBackend({("GET", "/evaluation/interviews"): (200, ivs),
                        ("GET", "/evaluation/assessors"): (200, assessors),
                        ("GET", "/requests"): (200, page([request_row()]))})
    client = fake.client()

    first, second = client.get_interviews(EVAL)
    assert first.start == datetime(2032, 6, 10, 9, 0)  # 08:00 UTC is 09:00 in Algiers, stored without zone
    assert (first.status, first.candidate_confirmed, first.version, first.type) == ("scheduled", True, 2, "technique")
    assert first.assessors == [AssessorSeat(assessor_id="usr_mehdi", criteria=["Architecture"])]
    assert (second.status, second.assessors) == ("needs_rescheduling", [])  # a withdrawn seat is not a seat
    assert client.get_assessors(EVAL)[0].skills == ["Architecture"]
    assert client.get_assessors(ASSESSOR) == []  # directory is internal-evaluator only: no call made
    assert client.get_assignments(EVAL) == {"req_1"}
    assert client.get_recruitments(EVAL)[0]["status"] == "open"
    assert all(c[4]["authorization"] == "Bearer t-eval" for c in fake.calls)


def test_assessor_reads_own_interviews_and_unavailability(schemas):
    mine = page([dict(id="int_1", candidate_name="Candidat Test", job_title="Dev", type="technical",
                      status="invited", starts_at="2032-06-10T08:00:00Z", ends_at="2032-06-10T09:00:00Z",
                      location="Salle 2", my_skills=[dict(id="skl_arch", label="Architecture")],
                      my_evaluation_status="none")])
    events = [dict(id="una_1", type="unavailability", start="2032-06-11T07:00:00Z", end="2032-06-11T10:00:00Z",
                   title="Indisponible"),
              dict(id="int_1", type="interview", start="2032-06-10T08:00:00Z", end="2032-06-10T09:00:00Z",
                   title="Entretien", status="invited", response="accepted")]
    schemas["MyInterviewPage"].model_validate(mine)
    for e in events:
        schemas["CalendarEvent"].model_validate(e)
    fake = FakeBackend({("GET", "/assessor/interviews"): (200, mine), ("GET", "/assessor/calendar"): (200, events)})
    client = fake.client()
    (iv,) = client.get_interviews(ASSESSOR)
    assert iv.assessors[0].assessor_id == "usr_mehdi" and iv.status == "scheduled"
    (block,) = client.get_unavailability(ASSESSOR)
    assert block.start == datetime(2032, 6, 11, 8, 0)
    assert fake.sent("GET", "/assessor/interviews")[0][2]["when"] == "upcoming"


# ---- manager request ----

def submitted(draft):
    return SubmittedRequest(request_id="", manager_id="usr_mgr", conversation_id="c", draft=draft,
                            review=HRReview(complete=True), briefing=HRBriefing(), submitted_at="2032-05-01")


def full_draft(**changes):
    values = dict(job_title="Développeur Java", headcount=2, location="Alger", start_date="2033-01-15",
                  reason="departure", responsibilities=["Concevoir des API"],
                  skills=[SkillRequirement(name="Java", category=SkillCategory.must_have)])
    return RecruitmentDraft(**{**values, **changes})


def test_submit_creates_then_submits(schemas):
    def create(body):
        schemas["RequestCreate"].model_validate(body)
        return 201, request_row("req_9", status="draft")

    def submit(body):
        schemas["SubmitIn"].model_validate(body)
        assert body == {"version": 1}
        return 200, request_row("req_9", status="submitted", version=2)

    fake = FakeBackend({("GET", "/requests"): (200, page([])), ("POST", "/requests"): create,
                        ("POST", "/requests/req_9/submit"): submit})
    assert fake.client().submit_hiring_request(MANAGER, submitted(full_draft())) == "req_9"
    sent = fake.sent("POST", "/requests")[0][3]
    assert sent["reason"] == "Départ" and sent["positions"] == [{"location": "Alger", "count": 2}]
    assert sent["skills"] == [{"name": "Java", "category": "must"}]


def test_submit_reuses_own_unsent_draft(schemas):
    def patch(body):
        schemas["RequestUpdate"].model_validate(body)
        assert body["version"] == 3
        return 200, request_row("req_5", status="draft", version=4)

    fake = FakeBackend({("GET", "/requests"): (200, page([request_row("req_5", status="draft", version=3)])),
                        ("PATCH", "/requests/req_5"): patch,
                        ("POST", "/requests/req_5/submit"): (200, request_row("req_5", status="submitted"))})
    assert fake.client().submit_hiring_request(MANAGER, submitted(full_draft())) == "req_5"
    assert not fake.sent("POST", "/requests")  # no second draft left behind on retry
    assert fake.sent("POST", "/requests/req_5/submit")[0][3] == {"version": 4}


def test_submit_incomplete_draft_posts_nothing():
    fake = FakeBackend({})
    with pytest.raises(InvalidStateError, match="date de démarrage"):
        fake.client().submit_hiring_request(MANAGER, submitted(full_draft(start_date="février 2033")))
    assert fake.calls == []


def test_hr_reads_requests(schemas):
    row = request_row(status="submitted")
    schemas["RequestOut"].model_validate(row)
    fake = FakeBackend({("GET", "/requests"): (200, page([row, request_row("req_2", status="draft")])),
                        ("GET", "/requests/req_1"): (200, row)})
    hr = UserContext(user_id="usr_hr", role=Role.hr, token="t-hr")
    (only,) = fake.client().list_hiring_requests(hr)  # drafts are not HR's business
    assert only.draft.headcount == 2 and only.draft.skills[0].category == SkillCategory.must_have
    assert fake.client().get_hiring_request(hr, "req_1").status == "submitted"


# ---- evaluation reminders ----

def test_missing_evaluations_and_reminders(schemas):
    done = interview_row(status="invited", assessors=[assessor_row(), assessor_row(
        "usr_samia", "Samia Demo", ("skl_com", "Communication"))])
    dashboard = dict(to_schedule=[], to_reschedule=[], pending_evaluations=[dict(
        interview=done, submitted=0, expected=2,
        missing_assessors=[dict(id="usr_mehdi", full_name="Mehdi Demo"), dict(id="usr_samia", full_name="Samia Demo")])])
    schemas["DashboardOut"].model_validate(dashboard)
    fake = FakeBackend({("GET", "/evaluation/dashboard"): (200, dashboard),
                        ("POST", "/evaluation/interviews/int_1/remind"): (200, {"reminded": 2})})
    client = fake.client()
    items = client.get_missing_evaluations(EVAL)
    assert [(m.assessor_id, m.criteria) for m in items] == [("usr_mehdi", ["Architecture"]),
                                                          ("usr_samia", ["Communication"])]
    out = client.send_evaluation_reminders(EVAL, items, idempotency_key="act_1")
    assert out == {"reminded": ["usr_mehdi", "usr_samia"], "emails": 2}
    (call,) = fake.sent("POST", "/evaluation/interviews/int_1/remind")  # one call per interview
    assert call[4]["idempotency-key"] == "act_1:int_1"


# ---- assessor unavailability ----

def block():
    return Unavailability(assessor_id="usr_mehdi", start=datetime(2032, 6, 10, 9), end=datetime(2032, 6, 10, 12),
                          reason="Formation")


def test_unavailability_withdraws_first(schemas):
    def withdraw(body):
        schemas["PeriodWithdrawIn"].model_validate(body)
        assert body["starts_at"] == "2032-06-10T09:00:00+01:00"
        return 200, {"withdrawn_interviews": ["int_1"], "availability_removed": False}

    def add(body):
        schemas["UnavailabilityIn"].model_validate(body)
        return 201, dict(id="una_1", type="unavailability", start="2032-06-10T08:00:00Z",
                         end="2032-06-10T11:00:00Z", title="Indisponible")

    fake = FakeBackend({("POST", "/assessor/withdrawals"): withdraw, ("POST", "/assessor/unavailabilities"): add})
    out = fake.client().declare_unavailability(ASSESSOR, block(), ["int_1"], idempotency_key="act_1")
    assert out == {"withdrawn_interviews": ["int_1"], "unavailability_id": "una_1"}
    assert [c[1] for c in fake.calls] == ["/assessor/withdrawals", "/assessor/unavailabilities"]


def test_unavailability_overlap_after_withdrawal_is_reported_not_hidden():
    fake = FakeBackend({
        ("POST", "/assessor/withdrawals"): (200, {"withdrawn_interviews": ["int_1"], "availability_removed": True}),
        ("POST", "/assessor/unavailabilities"): (409, dict(code="unavailability_overlap",
                                                            message="Cette période chevauche une autre indisponibilité.",
                                                            details=[]))})
    out = fake.client().declare_unavailability(ASSESSOR, block(), ["int_1"], idempotency_key="act_1")
    assert out["withdrawn_interviews"] == ["int_1"] and "chevauche" in out["unavailability_error"]


def test_unavailability_without_interviews_skips_withdrawal():
    fake = FakeBackend({("POST", "/assessor/unavailabilities"): (409, dict(
        code="unavailability_overlap", message="Cette période chevauche une autre indisponibilité.", details=[]))})
    with pytest.raises(InvalidStateError, match="chevauche"):
        fake.client().declare_unavailability(ASSESSOR, block(), [], idempotency_key="act_1")
    assert not fake.sent("POST", "/assessor/withdrawals")


# ---- shortlist scheduling ----

def test_shortlist_template_and_interview_creation(schemas):
    dashboard = dict(to_schedule=[dict(id="app_7", candidate=dict(id="cand_7", full_name="Candidat Sept"),
                                       cv_language="en", email_language="en", request_id="req_1",
                                       job_title="Dev", status="shortlisted")],
                     to_reschedule=[], pending_evaluations=[])
    grid = dict(id="grd_1", request_id="req_1", version_no=1, locked=False, locked_at=None, change_reason=None,
                version=1, criteria=[dict(id="crt_1", label="Conception", skill="Architecture", weight=1,
                                          scale_max=5, score_meanings={})])
    skills = [dict(id="skl_arch", label="Architecture")]
    schemas["DashboardOut"].model_validate(dashboard)
    schemas["GridOut"].model_validate(grid)

    def plan(body):
        schemas["InterviewPlan"].model_validate(body)
        return 201, interview_row("int_new", status="invited")

    fake = FakeBackend({("GET", "/evaluation/dashboard"): (200, dashboard),
                        ("GET", "/requests/req_1/grid"): (200, grid),
                        ("GET", "/evaluation/skills"): (200, skills),
                        ("GET", "/requests"): (200, page([request_row()])),
                        ("POST", "/evaluation/applications/app_7/interviews"): plan})
    client = fake.client()
    (cand,) = client.get_shortlist(EVAL, "req_1")
    assert (cand.application_id, cand.language) == ("app_7", "en")
    template = client.get_interview_template(EVAL, "req_1")
    assert template.criteria == ["Architecture"] and template.job_title == "Développeur Java"
    planned = Interview(interview_id="tmp", recruitment_id="req_1", application_id="app_7", candidate_label="Candidat Sept",
                        start=datetime(2032, 6, 14, 10), end=datetime(2032, 6, 14, 11), type="technique",
                        assessors=[AssessorSeat(assessor_id="usr_mehdi", criteria=["Architecture"])])
    out = client.create_interviews(EVAL, [planned], idempotency_key="run_abc")
    assert out["created"] == {"app_7": "int_new"}
    (call,) = fake.sent("POST", "/evaluation/applications/app_7/interviews")
    assert call[4]["idempotency-key"] == "run_abc:app_7"
    assert call[3]["type"] == "technical" and call[3]["starts_at"] == "2032-06-14T10:00:00+01:00"
    assert call[3]["assignments"] == [{"skill_id": "skl_arch", "assessor_id": "usr_mehdi"}]


def test_template_refuses_criteria_without_assessor_skill():
    grid = dict(id="grd_1", request_id="req_1", version_no=1, locked=False, locked_at=None, change_reason=None,
                version=1, criteria=[dict(id="crt_1", label="Négociation", skill=None, weight=1, scale_max=5,
                                          score_meanings={})])
    fake = FakeBackend({("GET", "/requests/req_1/grid"): (200, grid), ("GET", "/evaluation/skills"): (200, [])})
    with pytest.raises(InvalidStateError, match="Négociation"):
        fake.client().get_interview_template(EVAL, "req_1")


# ---- approved messages ----

def test_approved_messages_carry_the_backend_hash(schemas):
    messages = [dict(candidate_id="cand_1", interview_ids=["int_1"], kind="clarification", language="fr",
                     subject="Votre entretien", body="Bonjour,\n{{reschedule_url:int_1}}")]

    def send(body):
        schemas["CandidateMessageBatchIn"].model_validate(body)
        return 201, []

    fake = FakeBackend({("POST", "/evaluation/candidate-messages"): send})
    fake.client().send_approved_messages(EVAL, messages, "act_42")
    (call,) = fake.calls
    assert call[4]["idempotency-key"] == call[3]["approval"]["pending_action_id"] == "act_42"
    assert call[3]["approval"]["approved_by"] == "usr_eval"
    expected = json.dumps([{"body": messages[0]["body"], "candidate_id": "cand_1", "subject": "Votre entretien"}],
                          ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    import hashlib
    assert call[3]["approval"]["content_sha256"] == hashlib.sha256(expected.encode()).hexdigest() == content_sha256(messages)


def test_free_candidate_messages_stay_unavailable():
    with pytest.raises(BackendUnavailableError):
        FakeBackend({}).client().send_candidate_messages(EVAL, [{}], idempotency_key="k")


# ---- applications (recruiter, stage 6) ----

RECRUITER = UserContext(user_id="usr_rec", role=Role.recruiter, token="t-rec")


def application_item(aid="app_1", status="screening", version=3, name="Candidat A"):
    return dict(id=aid, candidate_id="cand_" + aid, candidate_name=name, status=status, classification="possible",
                source="recruiter", channel=None, received_at="2032-05-03T10:00:00Z", version=version,
                skills=["Java"], estimated_experience_months=36,
                matches=[dict(skill="Java", evidence_type="professional_project", page=1, quotation="API Java")])


def application_out(aid="app_1", status="shortlisted", version=4, reason="Bon profil Java"):
    return dict(id=aid, request_id="req_1", posting_id="pst_1", candidate_id="cand_" + aid, full_name="Candidat A",
                email="a@example.test", phone=None, city=None, status=status, classification="possible",
                screening_note=None, decision_reason=reason, decided_at="2032-05-10T10:00:00Z", source="recruiter",
                channel=None, cover_message=None, received_at="2032-05-03T10:00:00Z", version=version,
                documents=[], cv_profile=None, opinions=[])


def test_applications_are_mapped_without_contact_details(schemas):
    listing = dict(page([application_item(), application_item("app_2", status="received", name=None)]),
                   counts={"screening": 1, "received": 1})
    schemas["candidatures.ApplicationPage"].model_validate(listing)
    fake = FakeBackend({("GET", "/requests/req_1/applications"): (200, listing)})
    apps = fake.client().get_applications(RECRUITER, "req_1")
    assert [(a.application_id, a.status, a.candidate_label, a.version) for a in apps] == [
        ("app_1", "in_review", "Candidat A", 3), ("app_2", "new", "cand_app_2", 3)]
    assert "email" not in apps[0].model_dump()
    assert fake.client().get_applications(EVAL, "req_1") == []  # decisions are the recruiter's


def test_decide_sends_the_version_and_reason(schemas):
    def shortlist(body):
        schemas["candidatures.DecisionIn"].model_validate(body)
        return 200, application_out()
    schemas["candidatures.ApplicationOut"].model_validate(application_out())
    fake = FakeBackend({("POST", "/applications/app_1/shortlist"): shortlist})
    out = fake.client().decide_application(RECRUITER, "app_1", "shortlisted", "Bon profil Java", 3, "act_1")
    assert out["after"] == "shortlisted" and out["version"] == 4
    assert fake.sent("POST", "/applications/app_1/shortlist")[0][3] == {"version": 3,
                                                                       "justification": "Bon profil Java"}


def test_decide_retry_after_lost_response_is_success_only_if_already_applied(schemas):
    stale = (409, dict(code="stale_version", message="modified", details=[]))
    done = FakeBackend({("POST", "/applications/app_1/reject"): stale,
                        ("GET", "/applications/app_1"): (200, application_out(status="rejected", reason="Hors profil"))})
    assert done.client().decide_application(RECRUITER, "app_1", "rejected", "Hors profil", 3, "k")["after"] == "rejected"
    other = FakeBackend({("POST", "/applications/app_1/reject"): stale,
                         ("GET", "/applications/app_1"): (200, application_out(status="shortlisted"))})
    with pytest.raises(StaleDataError):
        other.client().decide_application(RECRUITER, "app_1", "rejected", "Hors profil", 3, "k")


def test_agent_access_matches_the_evidence_api_contract(schemas):
    """GET /requests/{id}/agent-access feeds app.roles.access.AccessControl (Fadoua's evidence API)."""
    import time
    from app.roles.access import Access, AccessControl
    from app.roles.backend import Identity
    body = dict(request_id="req_1", user_id="usr_rec", role="recruiter", stage="shortlist",
                expires_at=int(time.time()) + 60, authorized_ids=["app_1"], allowed_skills=["Java"],
                tools=["search_cvs", "why_not"])
    schemas["AgentAccessOut"].model_validate(body)
    assert set(Access.model_fields) == set(schemas["AgentAccessOut"].model_fields)
    fake = FakeBackend({("GET", "/requests/req_1/agent-access"): (200, body)})

    class Backend:
        @staticmethod
        def _client(token):
            return httpx.Client(base_url="http://backend.test", transport=httpx.MockTransport(fake),
                                headers={"Authorization": f"Bearer {token}"})

    me = Identity(id="usr_rec", full_name="R", email="r@example.test", role="recruiter", must_change_password=False)
    control = AccessControl(Backend())
    access = control.scope("t-rec", me, "req_1")
    assert control.available(access) == ["search_cvs", "why_not"]


# ---- errors ----

@pytest.mark.parametrize("status,code,error", [
    (401, "unauthenticated", AuthenticationError),
    (403, "wrong_role", PermissionDeniedError),
    (404, "not_found", NotFoundError),
    (409, "stale_version", StaleDataError),
    (409, "stale_version", StaleDataError),
    (409, "invalid_status", InvalidStateError),
    (409, "wrong_stage", InvalidStateError),
    (409, "overlaps_interview", InvalidStateError),
    (422, "validation_error", InvalidStateError),
    (429, "rate_limited", BackendUnavailableError),
    (500, "internal", BackendUnavailableError),
])
def test_error_mapping(status, code, error):
    fake = FakeBackend({("GET", "/evaluation/dashboard"): (status, dict(code=code, message="msg", details=[]))})
    with pytest.raises(error):
        fake.client()._dashboard(EVAL)


def test_unreachable_backend_and_missing_token():
    def boom(request):
        raise httpx.ConnectError("refused")
    client = HttpBackendClient("http://backend.test", transport=httpx.MockTransport(boom))
    with pytest.raises(BackendUnavailableError):
        client.get_interviews(EVAL)
    with pytest.raises(PermissionDeniedError):
        client.get_interviews(EVAL.model_copy(update={"token": None}))


def test_requests_hidden_for_roles_without_access():
    fake = FakeBackend({("GET", "/requests"): (403, dict(code="wrong_role", message="no", details=[]))})
    assert fake.client().get_recruitments(ASSESSOR) == []


# ---- the decision action end to end over HTTP (preview -> confirm) ----

def _decision_backend(stage=6, status="screening"):
    listing = dict(page([application_item(status=status)]), counts={})
    return FakeBackend({
        ("GET", "/requests"): (200, page([dict(request_row(), stage=stage)])),
        ("GET", "/requests/req_1/applications"): (200, listing),
        ("POST", "/applications/app_1/shortlist"): (200, application_out()),
    })


def test_decision_action_previews_then_writes_once():
    from types import SimpleNamespace
    from app.actions.application_decision import DecideApplication
    spec, fake = DecideApplication(), _decision_backend()
    client = fake.client()
    params, error = spec.clean({"candidate": "Candidat A", "decision": "retenir", "reason": "Bon profil Java"})
    assert error is None
    result = spec.prepare(params, RECRUITER, client)
    assert result.status == "ready" and result.preview == {"application_id": "app_1", "version": 3,
                                                          "before": "in_review", "decision": "shortlisted"}
    assert not fake.sent("POST", "/applications/app_1/shortlist")  # the preview writes nothing
    assert any("informez-le depuis l'application" in e for e in result.card.effects)
    action = SimpleNamespace(id="act_9", params=params, preview=result.preview)
    out, card = spec.execute(action, RECRUITER, client)
    assert out["after"] == "shortlisted" and len(fake.sent("POST", "/applications/app_1/shortlist")) == 1


@pytest.mark.parametrize("stage,status,expected", [
    (5, "screening", "étape 6"),
    (6, "received", "classez-la d'abord"),
    (6, "shortlisted", "rouvrez la décision"),
])
def test_decision_action_applies_backend_rules_before_the_card(stage, status, expected):
    from app.actions.application_decision import DecideApplication
    spec = DecideApplication()
    decision = "rejeter" if status == "shortlisted" else "retenir"
    params, _ = spec.clean({"candidate": "Candidat A", "decision": decision, "reason": "Profil"})
    result = spec.prepare(params, RECRUITER, _decision_backend(stage, status).client())
    assert result.status == "blocked" and expected in result.message


def test_calendar_window_fits_the_backend_limit():
    from datetime import datetime as dt
    from app.tools.backend_http import CALENDAR_DAYS
    limit = _from_source(MODULES / "gestion_evaluateur_interne" / "proposals.py", {"MAX_RANGE_DAYS"})["MAX_RANGE_DAYS"]
    assert CALENDAR_DAYS <= limit
    fake = FakeBackend({("GET", "/assessor/calendar"): (200, [])})
    fake.client().get_unavailability(ASSESSOR)
    params = fake.sent("GET", "/assessor/calendar")[0][2]
    span = dt.fromisoformat(params["to"]) - dt.fromisoformat(params["from"])
    assert span.days <= limit


def test_time_outside_declared_availability_is_busy_for_the_planner(schemas):
    """The backend books an assessor only inside a declared window (scheduling.covers)."""
    from datetime import datetime as dt, timezone
    from app.tools.backend_http import AVAILABILITY_DAYS, CALENDAR_DAYS, OUTSIDE_AVAILABILITY
    now = dt(2032, 6, 6, 6, 0, tzinfo=timezone.utc)  # Sunday 07:00 in Algiers
    windows = [dict(id="avl_1", starts_at="2032-06-06T08:00:00Z", ends_at="2032-06-06T11:00:00Z")]  # 09:00-12:00 local
    schemas["AssessorPage"].model_validate(page([dict(id="usr_b", full_name="B", interviews_this_week=0,
                                                      upcoming_interviews=0, skills=[], availabilities=windows)]))
    busy = HttpBackendClient.outside_availability("usr_b", windows, now)
    sunday = [(b.start.time().isoformat("minutes"), b.end.time().isoformat("minutes"))
              for b in busy if b.start.date().isoformat() == "2032-06-06"]
    assert sunday == [("12:00", "17:00")]  # free 09:00-12:00 only (09:00 is the agent's day start)
    monday = [b for b in busy if b.start.date().isoformat() == "2032-06-07"]
    assert len(monday) == 1 and monday[0].reason == OUTSIDE_AVAILABILITY  # nothing declared: whole day busy
    last = max(b.start.date() for b in busy)
    assert (last - now.date()).days == CALENDAR_DAYS and AVAILABILITY_DAYS < CALENDAR_DAYS


def test_every_call_is_marked_ai_assisted_for_the_backend_audit():
    fake = FakeBackend({("GET", "/assessor/calendar"): (200, []),
                        ("POST", "/applications/app_1/shortlist"): (200, application_out())})
    client = fake.client()
    client.get_unavailability(ASSESSOR)
    client.decide_application(RECRUITER, "app_1", "shortlisted", "Bon profil Java", 3, "act_7")
    assert all(c[4].get("x-ai-assisted") == "true" for c in fake.calls)
    assert fake.sent("POST", "/applications/app_1/shortlist")[0][4]["idempotency-key"] == "act_7"
