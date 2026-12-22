"""The backend measured against the cahier des charges (Training Camp XIII, Doxa recruitment).

Each test quotes the cahier line it proves. Everything goes through HTTP, except
`move_to_past`, which shifts an interview's slot so it counts as already held (time travel).
Stages 1-4 go through the HTTP helpers of tests/helpers.py; their branches are exercised in
detail by test_full_scenario.py and test_requests.py.
"""

import json
from datetime import timedelta
from pathlib import Path

import jsonschema
import pytest

from app.models import Role
from app.services.scheduling import WORKING_DAYS
from tests.pipeline import SERVICE_KEY, app_state, make_pdf, request_state, stage_action
from tests.stage7 import at, move_to_past, next_workday, token_from

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "backend" / "app" / "contracts"
CV_PAGES = (
    "Yasmine Benali - Oran\nCréation de tableaux de bord Power BI pour la banque.",
    "Projets\nProjet universitaire : analyse de ventes en SQL.",
)


def ok(r, code=200):
    assert r.status_code == code, f"{r.request.method} {r.request.url} -> {r.status_code} {r.text}"
    return r.json() if r.content else None


def refused(r, code, error=None):
    assert r.status_code == code, f"{r.request.method} {r.request.url} -> {r.status_code} {r.text}"
    if error:
        assert r.json()["code"] == error, r.json()


def kinds(client, headers) -> set[str]:
    page = ok(client.get("/notifications?page_size=100", headers=headers))
    return {n["kind"] for n in page["items"]}


def all_audit(client, hr) -> list[dict]:
    out, page = [], 1
    while True:
        body = ok(client.get(f"/audit-logs?page={page}&page_size=100", headers=hr))
        out += body["items"]
        if len(out) >= body["total"] or not body["items"]:
            return out
        page += 1


class Stage7:
    """The internal evaluator's tools for one journey: skills, assessors, availabilities."""

    def __init__(self, client, pipe, make_user, auth):
        self.client, self.p = client, pipe
        self.eh = pipe.h["evaluator"]
        self.assessors = {n: make_user(Role.ASSESSOR) for n in ("amel", "brahim", "chafia")}
        self.h = {n: auth(u) for n, u in self.assessors.items()}
        self.day = next_workday(2)
        self.day2 = self.day + timedelta(days=1)
        while self.day2.weekday() not in WORKING_DAYS:
            self.day2 += timedelta(days=1)
        self.sk = {
            k: ok(client.post("/evaluation/skills", json={"label": lbl}, headers=self.eh), 201)[
                "id"
            ]
            for k, lbl in {"sql": "Maîtrise SQL", "bi": "Power BI"}.items()
        }
        levels = {"amel": {"sql": 5}, "brahim": {"bi": 4}, "chafia": {"bi": 5, "sql": 3}}
        for who, lv in levels.items():
            ok(
                client.put(
                    f"/evaluation/assessors/{self.assessors[who].public_id}/skills",
                    json={"skills": [{"skill_id": self.sk[k], "level": n} for k, n in lv.items()]},
                    headers=self.eh,
                )
            )
            for d in (self.day, self.day2):
                ok(
                    client.post(
                        "/assessor/availabilities",
                        json={"starts_at": at(d, 8).isoformat(), "ends_at": at(d, 17).isoformat()},
                        headers=self.h[who],
                    ),
                    201,
                )

    def plan(self, app_id, start, pairs, mail) -> dict:
        mail.outbox.clear()
        iv = ok(
            self.client.post(
                f"/evaluation/applications/{app_id}/interviews",
                json={
                    "type": "technical",
                    "duration_minutes": 60,
                    "location": "Salle Atlas, Alger",
                    "starts_at": start.isoformat(),
                    "assignments": [
                        {"skill_id": self.sk[s], "assessor_id": self.assessors[a].public_id}
                        for s, a in pairs
                    ],
                },
                headers=self.eh,
            ),
            201,
        )
        # the candidate confirms from the signed link in the invitation e-mail
        token = token_from(mail.outbox[0]["body"])
        assert ok(self.client.get(f"/public/interview-links/{token}"))
        assert ok(self.client.post(f"/public/interview-links/{token}/confirm"))["status"] == (
            "confirmed"
        )
        return iv

    def evaluate(self, iv, who, skill, score, rec):
        url = f"/assessor/interviews/{iv['id']}/evaluation"
        ev = ok(
            self.client.put(
                url,
                json={
                    "version": 0,
                    "recommendation": rec,
                    "general_assessment": "Entretien mené selon la grille",
                    "scores": [
                        {"skill_id": self.sk[skill], "score": score, "observation": "Observé"}
                    ],
                },
                headers=self.h[who],
            )
        )
        ev = ok(
            self.client.post(f"{url}/submit", json={"version": ev["version"]}, headers=self.h[who])
        )
        assert ev["status"] == "submitted"

    def complete(self):
        req = request_state(self.client, self.p)
        return self.client.post(
            f"/evaluation/requests/{self.p.rid}/complete",
            json={"version": req["version"]},
            headers=self.eh,
        )


def _decide(client, p, app_id, action, why="Profil conforme au besoin exprimé"):
    v = app_state(client, p, app_id)["version"]
    return client.post(
        f"/applications/{app_id}/{action}",
        json={"version": v, "justification": why},
        headers=p.h["recruiter"],
    )


def _version(client, p, path, who="hr"):
    return ok(client.get(f"/requests/{p.rid}/{path}", headers=p.h[who]))["version"]


# =====================================================================================
# 1. The nine stages, end to end
# =====================================================================================


def test_nine_stages_end_to_end(client, pipe, make_user, auth, mail):
    """Cahier, section 03: "Expression du besoin -> Validation DRH -> Rédaction de l'offre ->
    Stratégie de recherche -> Réception des candidatures -> Présélection -> Évaluation ->
    Synthèse -> Décision finale"; "enregistrer les décisions (auteur, date)"."""
    p = pipe
    rh, hh, mh = p.h["recruiter"], p.h["hr"], p.h["manager"]
    assert p.req["stage"] == 5  # stages 1-4 done through HTTP by the fixture

    # ---------------------------------------------------------------- stage 5: applications
    # "Les CV sont déjà disponibles et associés aux offres": CVs come attached to the offer,
    # through the optional public form or registered by the recruiter from another channel.
    from tests.pipeline import apply

    a1 = ok(apply(client, p.posting_id, 1, cv=make_pdf(*CV_PAGES)), 201)["reference"]
    a2 = ok(apply(client, p.posting_id, 2), 201)["reference"]
    a3 = ok(
        client.post(
            f"/requests/{p.rid}/applications",
            json={"full_name": "Lina Haddad", "email": "lina@example.org", "channel": "Salon"},
            headers=rh,
        ),
        201,
    )["id"]
    doc = ok(
        client.post(
            f"/applications/{a3}/documents",
            data={"doc_type": "cv"},
            files={"file": ("cv_lina.pdf", make_pdf("CV de Lina Haddad"), "application/pdf")},
            headers=rh,
        ),
        201,
    )
    got = client.get(f"/applications/{a3}/documents/{doc['id']}/content", headers=rh)
    assert got.status_code == 200 and got.content.startswith(b"%PDF")

    # the extraction service imports the CV profile (agentic contract, with Idempotency-Key)
    cv = next(d for d in app_state(client, p, a1)["documents"] if d["doc_type"] == "cv")
    payload = json.loads((ROOT / "docs" / "request.example.json").read_text("utf-8"))
    payload.update(application_id=a1, document_id=cv["id"], document_sha256=cv["sha256"])
    receipt = ok(
        client.post(
            "/api/internal/candidates/import",
            json=payload,
            headers={**SERVICE_KEY, "Idempotency-Key": "import-a1-0001"},
        ),
        201,
    )
    schema = json.loads((CONTRACTS / "cv_import_response.schema.json").read_text("utf-8"))
    jsonschema.validate(receipt, schema)

    # the recruiter searches the CVs and classifies
    found = ok(client.get(f"/requests/{p.rid}/applications?skill=SQL", headers=rh))
    assert [i["id"] for i in found["items"]] == [a1] and found["items"][0]["matches"]
    v = app_state(client, p, a1)["version"]
    ok(
        client.patch(
            f"/applications/{a1}/classification",
            json={"version": v, "classification": "priority", "note": "Power BI et SQL"},
            headers=rh,
        )
    )
    access = ok(client.get(f"/requests/{p.rid}/agent-access", headers=rh))
    assert access["stage"] == "screening" and set(access["authorized_ids"]) == {a1, a2, a3}
    refused(_decide(client, p, a1, "shortlist"), 409)  # preselection has not started

    # ---------------------------------------------------------------- stage 6: preselection
    assert ok(stage_action(client, p, "preselection/start"))["stage"] == 6
    op = ok(
        client.post(
            f"/applications/{a1}/opinions",
            json={"question": "Ce profil convient-il à l'équipe BI ?"},
            headers=rh,
        ),
        201,
    )
    ok(
        client.post(
            f"/opinions/{op['id']}/answer",
            json={"opinion": "favorable", "comment": "À rencontrer"},
            headers=mh,
        )
    )
    ok(_decide(client, p, a1, "shortlist"))
    ok(_decide(client, p, a2, "shortlist"))
    ok(_decide(client, p, a3, "reject", "Expérience insuffisante en BI"))
    assert ok(stage_action(client, p, "preselection/complete"))["stage"] == 7

    # ---------------------------------------------------------------- stage 7: evaluation
    s7 = Stage7(client, p, make_user, auth)
    iv1 = s7.plan(a1, at(s7.day, 10), [("sql", "amel"), ("bi", "chafia")], mail)
    iv2 = s7.plan(a2, at(s7.day, 14), [("bi", "brahim")], mail)
    refused(s7.complete(), 409, "interviews_pending")
    move_to_past(iv1["id"])
    move_to_past(iv2["id"], hours_ago=3)
    s7.evaluate(iv1, "amel", "sql", 5, "favorable")
    s7.evaluate(iv1, "chafia", "bi", 2, "unfavorable")
    s7.evaluate(iv2, "brahim", "bi", 4, "favorable")
    assert ok(s7.complete())["stage"] == 8

    # ---------------------------------------------------------------- stage 8: synthesis
    evals = ok(client.get(f"/requests/{p.rid}/evaluations", headers=rh))
    assert {e["application_id"] for e in evals} == {a1, a2}
    cmp = ok(client.get(f"/requests/{p.rid}/comparison", headers=hh))
    row1 = next(r for r in cmp["candidates"] if r["application_id"] == a1)
    assert row1["manager_opinion"] == "favorable"
    assert "assessors_disagree" in {d["kind"] for d in row1["divergences"]}
    s = ok(client.post(f"/requests/{p.rid}/synthesis", headers=rh), 201)
    s = ok(
        client.patch(
            f"/requests/{p.rid}/synthesis",
            json={
                "version": s["version"],
                "summary": "Yasmine est la plus forte en SQL ; avis partagés sur Power BI.",
                "recommendations": [{"application_id": a1, "note": "À retenir"}],
            },
            headers=rh,
        )
    )
    assert ok(
        client.post(
            f"/requests/{p.rid}/synthesis/forward", json={"version": s["version"]}, headers=rh
        )
    )["status"] == ("forwarded")
    assert request_state(client, p)["stage"] == 9

    # ---------------------------------------------------------------- stage 9: decision
    # "dossier insuffisant -> demander un complément": back to stage 7 for one candidate
    ok(
        client.post(
            f"/requests/{p.rid}/decision",
            json={
                "kind": "hire",
                "application_ids": [a1],
                "justification": "Meilleur profil technique, avis favorable du manager",
            },
            headers=mh,
        ),
        201,
    )
    ok(
        client.post(
            f"/requests/{p.rid}/complementary-evaluations",
            json={"application_ids": [a2], "reason": "Un second entretien Power BI est utile"},
            headers=hh,
        ),
        201,
    )
    assert request_state(client, p)["stage"] == 7
    iv3 = s7.plan(a2, at(s7.day2, 9), [("bi", "chafia")], mail)
    move_to_past(iv3["id"], hours_ago=4)
    s7.evaluate(iv3, "chafia", "bi", 3, "reserved")
    assert ok(s7.complete())["stage"] == 8
    s2 = ok(client.post(f"/requests/{p.rid}/synthesis", headers=rh), 201)
    assert s2["round"] == 2
    ok(
        client.post(
            f"/requests/{p.rid}/synthesis/forward", json={"version": s2["version"]}, headers=rh
        )
    )
    assert len(ok(client.get(f"/requests/{p.rid}/syntheses", headers=hh))) == 2

    # "décision validée par la DRH et le manager"
    d = ok(
        client.post(
            f"/requests/{p.rid}/decision",
            json={
                "kind": "hire",
                "application_ids": [a1],
                "justification": "Confirmé après l'évaluation complémentaire",
            },
            headers=hh,
        ),
        201,
    )
    assert d["waiting_on"] == "manager"
    refused(stage_action(client, p, "close", "hr"), 409, "decision_not_validated")
    d = ok(
        client.post(
            f"/requests/{p.rid}/decision/validate",
            json={"version": _version(client, p, "decision", "manager")},
            headers=mh,
        )
    )
    assert d["status"] == "validated"
    assert app_state(client, p, a1)["status"] != "hired"  # not before HR's official record
    closed = ok(stage_action(client, p, "close", "hr"))
    assert [app_state(client, p, a)["status"] for a in (a1, a2, a3)] == [
        "hired",
        "rejected",
        "rejected",
    ]
    assert (closed["status"], closed["closure_kind"]) == ("closed", "completed")
    tracking = ok(client.get(f"/requests/{p.rid}/tracking", headers=mh))
    assert all(step["state"] == "done" for step in tracking["checklist"])

    # ---------------------------------------------------------------- record of decisions
    trail = all_audit(client, hh)  # the database holds this journey only
    for e in trail:
        assert e["at"] and e["action"]
        if e["actor_id"]:
            assert e["actor_role"]
    actions = {e["action"] for e in trail}
    PRINT = sorted(actions)
    for expected in (
        "request_submit",
        "request_approve",
        "posting_approve",
        "strategy_approve",
        "cv_imported",
        "opinion_given",
        "application_shortlisted",
        "application_rejected",
        "evaluation_submitted",
        "synthesis_forwarded",
        "decision_proposed",
        "decision_validated",
        "complementary_evaluation_requested",
        "request_close",
        "request_stage_preselection_started",
        "request_stage_preselection_completed",
        "request_stage_evaluation_completed",
        "request_stage_synthesis_forwarded",
        "request_stage_complementary_evaluation",
    ):
        assert expected in actions, (expected, PRINT)
    decisions = ok(client.get(f"/requests/{p.rid}/decisions", headers=hh))
    assert [x["status"] for x in decisions] == ["superseded", "validated"]
    for x in decisions:
        assert x["proposed_by"] and x["created_at"]
    final = decisions[-1]
    assert final["proposed_by"] == p.hr.public_id and final["hr_validated_at"]
    assert final["hr_validated_by"] == p.hr.public_id
    assert final["manager_validated_by"] == p.manager.public_id
    assert final["manager_validated_at"]

    # ---------------------------------------------------------------- each handover notifies
    assert {"application_received", "opinion_given", "evaluations_complete"} <= kinds(client, rh)
    assert {"opinion_requested", "synthesis_forwarded", "decision_to_validate"} <= kinds(client, mh)
    assert {"synthesis_forwarded"} <= kinds(client, hh)
    assert {"complementary_evaluation"} <= kinds(client, p.h["evaluator"])


# =====================================================================================
# 2. Branches of the diagram
# =====================================================================================


def test_request_refused_by_hr_ends_the_flow(client, make_user, auth):
    """Section 03: "Validation DRH -> refusée -> fin du processus"."""
    from tests.helpers import submitted_request

    manager, hr = make_user(Role.MANAGER), make_user(Role.HR)
    mh, hh = auth(manager), auth(hr)
    req = submitted_request(client, mh)
    rejected = ok(
        client.post(
            f"/requests/{req['id']}/review/reject",
            json={"version": req["version"], "reason_code": "budget", "reason_text": "Gel 2027"},
            headers=hh,
        )
    )
    assert rejected["status"] == "rejected"
    refused(client.post(f"/requests/{req['id']}/posting", headers=hh), 403)
    for path in ("submit", "review/approve"):
        r = client.post(
            f"/requests/{req['id']}/{path}",
            json={"version": rejected["version"]},
            headers=mh if path == "submit" else hh,
        )
        assert r.status_code == 409, (path, r.text)
    assert "request_rejected" in kinds(client, mh)
    tracking = ok(client.get(f"/requests/{req['id']}/tracking", headers=mh))
    assert tracking["waiting_on"] is None


def test_final_decision_refused_then_new_proposal(client, pipe, make_user):
    """Section 03: the decision needs both sides; a refusal sends it back for a new proposal."""
    from tests.pipeline import to_stage_7
    from tests.test_decision import _complete, _forwarded, evaluate

    apps = to_stage_7(client, pipe, 2)
    evaluate(apps[0], make_user(Role.ASSESSOR), {"SQL": 4})
    assert _complete(client, pipe).status_code == 200
    _forwarded(client, pipe, [apps[0]])
    d = ok(
        client.post(
            f"/requests/{pipe.rid}/decision",
            json={"kind": "hire", "application_ids": [apps[0]], "justification": "Bon profil SQL"},
            headers=pipe.h["hr"],
        ),
        201,
    )
    d = ok(
        client.post(
            f"/requests/{pipe.rid}/decision/refuse",
            json={"version": d["version"], "reason": "Le poste sera redéfini en 2027"},
            headers=pipe.h["manager"],
        )
    )
    assert d["status"] == "refused" and d["refused_by"] == pipe.manager.public_id
    assert "decision_refused" in kinds(client, pipe.h["hr"])
    ok(
        client.post(
            f"/requests/{pipe.rid}/decision",
            json={"kind": "hire_nobody", "application_ids": [], "justification": "Poste gelé"},
            headers=pipe.h["manager"],
        ),
        201,
    )


# =====================================================================================
# 3. Six spaces: every route x every role, derived from the code
# =====================================================================================


def _gate(route):
    """Roles allowed by the route's role/permission dependency, or None (any signed-in user)."""
    import inspect

    from app.services.permissions import PERMISSIONS
    from tests.test_route_protection import _calls

    allowed = None
    for call in _calls(route.dependant):
        if getattr(call, "__name__", "") != "checker":
            continue
        free = inspect.getclosurevars(call).nonlocals
        roles = PERMISSIONS[free["action"]] if "action" in free else frozenset(free["roles"])
        allowed = roles if allowed is None else allowed & roles
    return allowed


def test_six_spaces_role_matrix(app, client, make_user, auth):
    """Cahier: six spaces (manager, DRH, recruteur, évaluateur interne, évaluateur, candidat);
    "gestion des droits d'accès". A role outside a route's gate gets 403 wrong_role before any
    lookup; an allowed role never does; the candidate (no account) gets 401."""
    import re

    from tests.test_route_protection import (
        OPEN_PREFIXES,
        OPEN_ROUTES,
        SERVICE_KEY_PREFIXES,
        all_routes,
    )

    headers = {role: auth(make_user(role)) for role in Role}
    problems, checked = [], 0
    for route in all_routes(app.routes):
        for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
            if (method, route.path) in OPEN_ROUTES or route.path.startswith(
                OPEN_PREFIXES + SERVICE_KEY_PREFIXES
            ):
                continue
            allowed = _gate(route)
            path = re.sub(r"\{[^}]+\}", "zz0missing", route.path)
            kw = {"json": {}} if method in ("POST", "PUT", "PATCH") else {}
            r = client.request(method, path, **kw)
            if r.status_code != 401:
                problems.append(f"anonymous {method} {route.path} -> {r.status_code}")
            for role, h in headers.items():
                r = client.request(method, path, headers=h, **kw)
                checked += 1
                denied = r.status_code == 403 and r.json().get("code") == "wrong_role"
                should_deny = allowed is not None and role not in allowed
                if r.status_code >= 500 or denied != should_deny:
                    problems.append(f"{role.value} {method} {route.path} -> {r.status_code}")
    assert checked > 600
    assert problems == []


# =====================================================================================
# 4. Stage-transition rules
# =====================================================================================

ACTIONS = {
    # name: (who, method, path, body) - each valid at exactly one stage
    "posting": ("recruiter", "post", "/requests/{rid}/posting", None),
    "strategy": ("recruiter", "post", "/requests/{rid}/strategy", None),
    "preselection_start": ("recruiter", "post", "/requests/{rid}/preselection/start", "v"),
    "preselection_complete": ("recruiter", "post", "/requests/{rid}/preselection/complete", "v"),
    "evaluation_complete": ("evaluator", "post", "/evaluation/requests/{rid}/complete", "v"),
    "synthesis": ("recruiter", "post", "/requests/{rid}/synthesis", None),
    "decision": ("hr", "post", "/requests/{rid}/decision", "decision"),
    "close": ("hr", "post", "/requests/{rid}/close", "v"),
}
VALID_AT = {
    "posting": 3,
    "strategy": 4,
    "preselection_start": 5,
    "preselection_complete": 6,
    "evaluation_complete": 7,
    "synthesis": 8,
    "decision": 9,
    "close": 9,
}


def _call(client, p, name):
    who, method, path, body = ACTIONS[name]
    p.req = request_state(client, p)
    if body == "v":
        body = {"version": p.req["version"]}
    elif body == "decision":
        body = {"kind": "hire_nobody", "application_ids": [], "justification": "Test d'étape"}
    return getattr(client, method)(path.format(rid=p.rid), json=body, headers=p.h[who])


@pytest.mark.parametrize("stage", [5, 6, 7, 8, 9])
def test_every_stage_action_is_refused_at_the_wrong_stage(client, pipe, make_user, stage):
    """Cahier: "règles de passage d'une étape à l'autre". An action outside its stage is a 409
    and changes nothing."""
    from tests.pipeline import applied, decide
    from tests.test_decision import _complete, _forwarded, evaluate

    if stage >= 6:
        a = applied(client, pipe, 1)
        assert stage_action(client, pipe, "preselection/start").status_code == 200
    if stage >= 7:
        assert decide(client, pipe, a, "shortlist").status_code == 200
        assert stage_action(client, pipe, "preselection/complete").status_code == 200
    if stage >= 8:
        evaluate(a, make_user(Role.ASSESSOR), {"SQL": 4})
        assert _complete(client, pipe).status_code == 200
    if stage >= 9:
        _forwarded(client, pipe, [a])
    assert request_state(client, pipe)["stage"] == stage
    for name, valid in VALID_AT.items():
        if valid == stage:
            continue
        before = request_state(client, pipe)
        r = _call(client, pipe, name)
        assert r.status_code == 409, (stage, name, r.status_code, r.text)
        after = request_state(client, pipe)
        assert (after["stage"], after["version"]) == (before["stage"], before["version"])


def test_stage_history_records_author_and_date(client, pipe, db):
    """Cahier: "enregistrer les décisions (auteur, date)" for every stage change."""
    from app.models import StatusHistory
    from tests.pipeline import to_stage_7

    to_stage_7(client, pipe, 2)
    from sqlalchemy import select

    rows = db.scalars(
        select(StatusHistory)
        .where(StatusHistory.entity_type == "request_stage")
        .order_by(StatusHistory.id)
    ).all()
    assert [(r.from_status, r.to_status) for r in rows] == [
        ("3", "4"),
        ("4", "5"),
        ("5", "6"),
        ("6", "7"),
    ]
    assert all(r.actor_id and r.at for r in rows)
    assert {r.actor_id for r in rows[2:]} == {pipe.recruiter.id}


# =====================================================================================
# 5. Documents: storage, search, consultation
# =====================================================================================


def test_documents_storage_integrity_and_isolation(client, pipe, make_user, auth):
    """Cahier: "le stockage, la recherche et la consultation des documents"."""
    import hashlib

    from app.core.errors import AppError
    from app.services import storage
    from tests.helpers import approved_request, assign
    from tests.pipeline import PNG, applied

    a1 = applied(client, pipe, 1)
    doc = next(d for d in app_state(client, pipe, a1)["documents"] if d["doc_type"] == "cv")
    got = client.get(f"/applications/{a1}/documents/{doc['id']}/content", headers=pipe.h["hr"])
    assert got.status_code == 200
    assert hashlib.sha256(got.content).hexdigest() == doc["sha256"]
    assert got.headers["cache-control"] == "no-store"
    assert "attachment" in got.headers["content-disposition"]

    # a CV must be a PDF or DOCX, checked on the bytes, not the name
    r = client.post(
        f"/applications/{a1}/documents",
        data={"doc_type": "cv"},
        files={"file": ("cv.pdf", PNG, "application/pdf")},
        headers=pipe.h["recruiter"],
    )
    refused(r, 415, "unsupported_file_type")

    # a document reached through another application does not exist
    a2 = applied(client, pipe, 2)
    refused(
        client.get(f"/applications/{a2}/documents/{doc['id']}/content", headers=pipe.h["hr"]),
        404,
    )
    # a recruiter of another request does not see it either
    other = make_user(Role.RECRUITER)
    req2 = approved_request(client, pipe.h["manager"], pipe.h["hr"])
    assign(client, pipe.h["hr"], other, req2, "recruiter")
    refused(
        client.get(f"/applications/{a1}/documents/{doc['id']}/content", headers=auth(other)),
        404,
    )
    # storage keys never escape the storage root
    for key in ("../../etc/passwd", "..\\..\\windows\\win.ini", "/etc/passwd"):
        with pytest.raises(AppError):
            storage.path_for(key)


# =====================================================================================
# 6. Innovation pistes
# =====================================================================================


def test_must_have_and_learnable_skills(client, pipe):
    """Piste: distinguish the skills that are required from those that can be learned."""
    req = request_state(client, pipe)
    cats = {s["name"]: s["category"] for s in req["skills"]}
    assert cats == {"SQL": "must", "Power BI": "learnable"}
    access = None
    from tests.pipeline import applied

    applied(client, pipe, 1)
    access = ok(client.get(f"/requests/{pipe.rid}/agent-access", headers=pipe.h["recruiter"]))
    assert {"SQL", "Power BI"} <= set(access["allowed_skills"])


def test_hundreds_of_cvs_stay_searchable(client, pipe, db):
    """Piste: "plusieurs centaines de CV". 300 applications with imported profiles (written in
    bulk, as an import batch would): filters, totals and paging stay exact and fast."""
    import copy
    import hashlib
    import time

    from sqlalchemy import select

    from app.models import Application, Candidate, CandidateDocument, JobPosting
    from app.services.cv_profile import build_profile

    posting = db.scalar(select(JobPosting).where(JobPosting.public_id == pipe.posting_id))
    base = json.loads((ROOT / "docs" / "request.example.json").read_text("utf-8"))
    for i in range(300):
        c = Candidate(full_name=f"Candidat {i}", email=f"c{i}@example.org")
        db.add(c)
        db.flush()
        a = Application(candidate_id=c.id, posting_id=posting.id, source="recruiter")
        db.add(a)
        db.flush()
        sha = hashlib.sha256(f"cv {i}".encode()).hexdigest()
        d = CandidateDocument(application_id=a.id, sha256=sha, doc_type="cv")
        db.add(d)
        db.flush()
        payload = copy.deepcopy(base)
        payload["document_sha256"] = sha
        prof = payload["profile"]
        prof["estimated_experience_months"] = i % 60
        if i % 3 == 0:  # one in three knows Python
            prof["skills"] = [*prof["skills"], "Python"]
        db.add(build_profile(payload, a.id, d))
    db.commit()

    rh = pipe.h["recruiter"]
    t0 = time.perf_counter()
    page = ok(
        client.get(f"/requests/{pipe.rid}/applications?skill=python&page_size=50", headers=rh)
    )
    elapsed = time.perf_counter() - t0
    assert page["total"] == 100 and len(page["items"]) == 50
    assert elapsed < 3, f"search took {elapsed:.2f}s"
    seen = {i["id"] for i in page["items"]}
    page2 = ok(
        client.get(
            f"/requests/{pipe.rid}/applications?skill=python&page_size=50&page=2", headers=rh
        )
    )
    assert len(page2["items"]) == 50 and not seen & {i["id"] for i in page2["items"]}
    top = ok(
        client.get(
            f"/requests/{pipe.rid}/applications?min_experience_months=55&sort=-experience",
            headers=rh,
        )
    )
    assert top["total"] == 25  # 5 values (55..59) x 5 cycles
    months = [i["estimated_experience_months"] for i in top["items"]]
    assert months == sorted(months, reverse=True)
    q = ok(client.get(f"/requests/{pipe.rid}/applications?q=tableaux%20de%20bord", headers=rh))
    assert q["total"] == 300


# =====================================================================================
# 7. APIs for the Frontend and agentic AI teams
# =====================================================================================


def test_identity_and_contract_endpoints(client, pipe):
    """Cahier: "des APIs consommables par les équipes Frontend et IA agentique"."""
    me = ok(client.get("/auth/me", headers=pipe.h["recruiter"]))
    assert set(me) >= {"id", "full_name", "email", "role", "must_change_password"}
    assert me["role"] == "recruiter"
    spec = ok(client.get("/openapi.json"))
    paths = spec["paths"]
    for p in (
        "/requests/{request_id}/applications",
        "/requests/{request_id}/agent-access",
        "/api/internal/candidates/import",
        "/requests/{request_id}/comparison",
        "/requests/{request_id}/decision",
    ):
        assert p in paths, p
    # the import refuses calls without the service key
    refused(client.post("/api/internal/candidates/import", json={}), 401)
    # CORS lets the Frontend send the idempotency and AI-assisted headers
    r = client.options(
        "/requests",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "idempotency-key,x-ai-assisted,authorization",
        },
    )
    if r.status_code == 200:  # only when the origin is configured
        allowed = r.headers["access-control-allow-headers"].lower()
        assert "idempotency-key" in allowed and "x-ai-assisted" in allowed
