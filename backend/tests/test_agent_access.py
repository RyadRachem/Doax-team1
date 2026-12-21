"""GET /requests/{id}/agent-access: the scope the agentic RAG must fetch before every search
(agentic/GUARDRAILS.md, decision D42). Least privilege, fail closed, 404 outside scope."""

import time

from sqlalchemy import select, update

from app.core.database import new_session
from app.models import JobPosting, RecruitmentRequest, Role
from tests.pipeline import applied, decide, stage_action, to_stage_7
from tests.stage7 import at, planned, w  # noqa: F401

KEYS = {
    "request_id",
    "user_id",
    "role",
    "stage",
    "expires_at",
    "authorized_ids",
    "allowed_skills",
    "tools",
}


def _access(client, rid: str, headers):
    return client.get(f"/requests/{rid}/agent-access", headers=headers)


def _ok(client, rid: str, headers) -> dict:
    r = _access(client, rid, headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == KEYS
    assert 0 < body["expires_at"] - time.time() <= 61  # Unix seconds, valid for 60 s
    return body


def test_recruiter_screening_then_shortlist(client, pipe):
    a1, a2 = applied(client, pipe, 1), applied(client, pipe, 2)
    body = _ok(client, pipe.rid, pipe.h["recruiter"])
    assert body["request_id"] == pipe.rid
    assert body["user_id"] == pipe.recruiter.public_id
    assert body["role"] == "recruiter" and body["stage"] == "screening"
    assert body["tools"] == ["search_cvs", "why_not"]
    assert sorted(body["authorized_ids"]) == sorted([a1, a2])
    assert body["allowed_skills"]  # the request's skills and grid criteria
    assert body["allowed_skills"] == sorted(body["allowed_skills"], key=str.casefold)

    assert stage_action(client, pipe, "preselection/start").status_code == 200
    assert decide(client, pipe, a2, "reject").status_code == 200
    body = _ok(client, pipe.rid, pipe.h["recruiter"])
    assert body["stage"] == "shortlist"
    assert body["authorized_ids"] == [a1]  # decided applications drop out


def test_manager_and_hr_get_no_tools(client, pipe):
    applied(client, pipe, 1)
    for who in ("manager", "hr"):
        body = _ok(client, pipe.rid, pipe.h[who])
        assert body["tools"] == [] and body["authorized_ids"] == []
        assert body["allowed_skills"] == [] and body["stage"] == "none"


def test_no_application_means_no_tool(client, pipe):
    body = _ok(client, pipe.rid, pipe.h["recruiter"])
    assert body["stage"] == "screening"
    assert body["tools"] == [] and body["authorized_ids"] == []


def test_internal_evaluator_at_stage_7_reads_shortlisted_only(client, pipe):
    shortlisted, rejected = to_stage_7(client, pipe, 2)
    body = _ok(client, pipe.rid, pipe.h["evaluator"])
    assert body["role"] == "internal_evaluator" and body["stage"] == "evaluation"
    assert body["tools"] == ["why_not"]
    assert body["authorized_ids"] == [shortlisted]
    assert rejected not in body["authorized_ids"]
    # the recruiter has no evidence tool once preselection is over
    body = _ok(client, pipe.rid, pipe.h["recruiter"])
    assert body["stage"] == "none" and body["tools"] == []


def test_outside_scope_is_404(client, pipe, make_user, auth):
    applied(client, pipe, 1)
    for role in (Role.RECRUITER, Role.MANAGER, Role.INTERNAL_EVALUATOR, Role.ASSESSOR):
        assert _access(client, pipe.rid, auth(make_user(role))).status_code == 404
    assert _access(client, "req_doesnotexist", pipe.h["hr"]).status_code == 404
    assert client.get(f"/requests/{pipe.rid}/agent-access").status_code == 401


def _request_at_stage_7(posting_id: int) -> str:
    """Test shortcut: the stage 7 world is built directly at status approved."""
    db = new_session()
    try:
        req = db.scalar(
            select(RecruitmentRequest)
            .join(JobPosting, JobPosting.request_id == RecruitmentRequest.id)
            .where(JobPosting.id == posting_id)
        )
        db.execute(
            update(RecruitmentRequest).where(RecruitmentRequest.id == req.id).values(stage=7)
        )
        db.commit()
        return req.public_id
    finally:
        db.close()


def test_assessor_reads_only_the_interviews_he_holds(client, w):  # noqa: F811
    planned(client, w, 0, at(w.day, 9), [("archi", "amel")])
    planned(client, w, 1, at(w.day, 11), [("bdd", "chafia")])
    rid = _request_at_stage_7(w.apps[0].posting_id)

    amel = _ok(client, rid, w.h["amel"])
    assert amel["role"] == "assessor" and amel["stage"] == "interview"
    assert amel["tools"] == ["why_not"]
    assert amel["authorized_ids"] == [w.apps[0].public_id]
    chafia = _ok(client, rid, w.h["chafia"])
    assert chafia["authorized_ids"] == [w.apps[1].public_id]
    # an assessor with no interview on this request does not see it at all
    assert _access(client, rid, w.h["brahim"]).status_code == 404
