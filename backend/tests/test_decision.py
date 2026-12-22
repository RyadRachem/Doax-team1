"""Stage 7 -> 8 hand-over, stage 8 (evaluations, comparison, synthesis), stage 9 (dual
validation, complementary evaluation, closing) and request cancellation."""

from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select, update

from app.core.database import new_session
from app.core.security import utcnow
from app.models import (
    Application,
    Evaluation,
    EvaluationScore,
    Interview,
    Notification,
    Role,
    Skill,
    User,
)
from tests.pipeline import (
    Pipe,
    app_state,
    request_state,
    stage_action,
    to_stage_7,
)


def evaluate(app_public_id: str, assessor: User, notes: dict[str, int], rec: str = "favorable"):
    """Records a held interview with one submitted evaluation, as stage 7 would."""
    db = new_session()
    try:
        app = db.scalar(select(Application).where(Application.public_id == app_public_id))
        start = utcnow() - timedelta(days=1)
        iv = Interview(
            application_id=app.id,
            type="technical",
            status="evaluated",
            starts_at=start,
            ends_at=start + timedelta(hours=1),
            duration_minutes=60,
            location="Salle Atlas",
            planned_by=assessor.id,
        )
        db.add(iv)
        db.flush()
        ev = Evaluation(interview_id=iv.id, assessor_id=assessor.id, status="draft")
        db.add(ev)
        db.flush()
        for label, score in notes.items():
            skill = db.scalar(select(Skill).where(Skill.label == label))
            if skill is None:
                skill = Skill(label=label)
                db.add(skill)
                db.flush()
            db.add(EvaluationScore(evaluation_id=ev.id, skill_id=skill.id, score=score))
        db.flush()
        ev.status = "submitted"  # scores are locked from here on (database trigger)
        ev.general_assessment = "Entretien solide"
        ev.recommendation = rec
        ev.score = Decimal(sum(notes.values()) / len(notes)).quantize(Decimal("0.01"))
        ev.submitted_at = utcnow()
        if app.status == "shortlisted":
            app.status = "evaluated"
            app.version += 1
        db.commit()
    finally:
        db.close()


@pytest.fixture
def at8(client, pipe: Pipe, make_user):
    """Two shortlisted candidates evaluated, one rejected at preselection; stage 8."""
    apps = to_stage_7(client, pipe, 3)
    assessor = make_user(Role.ASSESSOR)
    evaluate(apps[0], assessor, {"SQL": 5, "Communication": 4})
    evaluate(apps[1], assessor, {"SQL": 3, "Communication": 5}, rec="reserved")
    r = _complete(client, pipe)
    assert r.status_code == 200, r.text
    return apps


def _complete(client, p: Pipe):
    p.req = request_state(client, p)
    return client.post(
        f"/evaluation/requests/{p.rid}/complete",
        json={"version": p.req["version"]},
        headers=p.h["evaluator"],
    )


def _forwarded(client, p: Pipe, recs: list[str]) -> dict:
    rh = p.h["recruiter"]
    s = client.post(f"/requests/{p.rid}/synthesis", headers=rh)
    assert s.status_code == 201, s.text
    s = client.patch(
        f"/requests/{p.rid}/synthesis",
        json={
            "version": s.json()["version"],
            "summary": "Deux profils solides ; le premier est plus fort techniquement.",
            "recommendations": [{"application_id": a, "note": "À retenir"} for a in recs],
        },
        headers=rh,
    )
    assert s.status_code == 200, s.text
    r = client.post(
        f"/requests/{p.rid}/synthesis/forward", json={"version": s.json()["version"]}, headers=rh
    )
    assert r.status_code == 200, r.text
    return r.json()


def _propose(client, p: Pipe, who: str, kind: str = "hire", apps=None):
    return client.post(
        f"/requests/{p.rid}/decision",
        json={
            "kind": kind,
            "application_ids": apps or [],
            "justification": "Meilleur profil technique et bon avis du manager",
        },
        headers=p.h[who],
    )


def _validate(client, p: Pipe, who: str):
    d = client.get(f"/requests/{p.rid}/decision", headers=p.h[who]).json()
    return client.post(
        f"/requests/{p.rid}/decision/validate", json={"version": d["version"]}, headers=p.h[who]
    )


# ---------------- stage 7 -> 8 ----------------


def test_evaluator_completes_stage_7(client, pipe, make_user, db):
    apps = to_stage_7(client, pipe, 2)
    r = _complete(client, pipe)
    assert r.status_code == 409 and r.json()["code"] == "nothing_evaluated"
    evaluate(apps[0], make_user(Role.ASSESSOR), {"SQL": 4})
    # a pending interview blocks the hand-over
    db.execute(update(Interview).values(status="confirmed"))
    db.commit()
    assert _complete(client, pipe).json()["code"] == "interviews_pending"
    db.execute(update(Interview).values(status="evaluated"))
    db.commit()
    assert _complete(client, pipe).status_code == 200
    assert request_state(client, pipe)["stage"] == 8
    told = db.scalars(
        select(Notification.user_id).where(Notification.kind == "evaluations_complete")
    ).all()
    assert told == [pipe.recruiter.id]


def test_only_evaluator_completes(client, pipe):
    to_stage_7(client, pipe, 1)
    pipe.req = request_state(client, pipe)
    r = client.post(
        f"/evaluation/requests/{pipe.rid}/complete",
        json={"version": pipe.req["version"]},
        headers=pipe.h["recruiter"],
    )
    assert r.status_code == 403


# ---------------- stage 8 ----------------


def test_evaluations_and_comparison_read_access(client, pipe, at8, make_user, auth):
    assert request_state(client, pipe)["stage"] == 8
    for who in ("recruiter", "hr", "manager"):
        r = client.get(f"/requests/{pipe.rid}/evaluations", headers=pipe.h[who])
        assert r.status_code == 200, (who, r.text)
        assert len(r.json()) == 2
    one = client.get(
        f"/requests/{pipe.rid}/evaluations?application_id={at8[0]}", headers=pipe.h["hr"]
    ).json()
    assert one[0]["evaluations"][0]["recommendation"] == "favorable"
    assert {s["skill"] for s in one[0]["evaluations"][0]["scores"]} == {"SQL", "Communication"}
    r = client.get(f"/requests/{pipe.rid}/comparison", headers=pipe.h["recruiter"])
    assert r.status_code == 200
    cmp = r.json()
    assert {c["label"] for c in cmp["criteria"]} == {"SQL", "Communication"}
    assert [row["application_id"] for row in cmp["candidates"]] == at8[:2]
    sql = next(c["skill_id"] for c in cmp["criteria"] if c["label"] == "SQL")
    assert cmp["candidates"][0]["scores"][sql][0]["score"] == 5
    assert "total" not in r.text  # no aggregate across criteria
    # assessors and evaluators do not read the synthesis side
    assert (
        client.get(f"/requests/{pipe.rid}/comparison", headers=pipe.h["evaluator"]).status_code
        == 403
    )
    other = auth(make_user(Role.RECRUITER))
    assert client.get(f"/requests/{pipe.rid}/comparison", headers=other).status_code == 404


def test_evaluations_not_readable_before_stage_7(client, pipe):
    r = client.get(f"/requests/{pipe.rid}/evaluations", headers=pipe.h["recruiter"])
    assert r.status_code == 409


def test_synthesis_draft_and_forward(client, pipe, at8, db):
    rh = pipe.h["recruiter"]
    s = client.post(f"/requests/{pipe.rid}/synthesis", headers=rh).json()
    assert client.post(f"/requests/{pipe.rid}/synthesis", headers=rh).status_code == 409
    # HR does not see a draft
    assert client.get(f"/requests/{pipe.rid}/synthesis", headers=pipe.h["hr"]).status_code == 404
    # only evaluated candidates can be recommended
    r = client.patch(
        f"/requests/{pipe.rid}/synthesis",
        json={"version": s["version"], "recommendations": [{"application_id": at8[2]}]},
        headers=rh,
    )
    assert r.status_code == 422
    r = client.post(
        f"/requests/{pipe.rid}/synthesis/forward", json={"version": s["version"]}, headers=rh
    )
    assert r.status_code == 422  # no summary yet
    fwd = _forwarded_from_draft(client, pipe, s, [at8[0]])
    assert fwd["status"] == "forwarded"
    assert request_state(client, pipe)["stage"] == 9
    seen = client.get(f"/requests/{pipe.rid}/synthesis", headers=pipe.h["manager"]).json()
    assert seen["recommendations"][0]["candidate_name"] == "Candidate 1"
    told = set(
        db.scalars(select(Notification.user_id).where(Notification.kind == "synthesis_forwarded"))
    )
    assert told == {pipe.hr.id, pipe.manager.id}


def _forwarded_from_draft(client, p, s, recs):
    rh = p.h["recruiter"]
    s = client.patch(
        f"/requests/{p.rid}/synthesis",
        json={
            "version": s["version"],
            "summary": "Synthèse",
            "recommendations": [{"application_id": a} for a in recs],
        },
        headers=rh,
    ).json()
    return client.post(
        f"/requests/{p.rid}/synthesis/forward", json={"version": s["version"]}, headers=rh
    ).json()


# ---------------- stage 9: dual validation ----------------


def test_hire_needs_both_hr_and_manager(client, pipe, at8):
    _forwarded(client, pipe, [at8[0]])
    assert _propose(client, pipe, "recruiter", apps=[at8[0]]).status_code == 403
    r = _propose(client, pipe, "manager", apps=[at8[0]])
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["status"] == "pending" and d["waiting_on"] == "hr"
    assert _propose(client, pipe, "hr", apps=[at8[1]]).status_code == 409  # one at a time
    # the manager cannot validate his own side twice, nor refuse his own proposal
    assert _validate(client, pipe, "manager").status_code == 409
    r = client.post(
        f"/requests/{pipe.rid}/decision/refuse",
        json={"version": d["version"], "reason": "Je change d'avis sur ce point"},
        headers=pipe.h["manager"],
    )
    assert r.status_code == 403
    # closing is refused until validated
    assert stage_action(client, pipe, "close", "hr").json()["code"] == "decision_not_validated"
    r = _validate(client, pipe, "hr")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "validated"
    # both approvals do not hire anyone yet: only HR's official record does
    assert app_state(client, pipe, at8[0])["status"] == "evaluated"
    assert app_state(client, pipe, at8[1])["status"] == "evaluated"
    # complementary evaluation no longer possible
    r = client.post(
        f"/requests/{pipe.rid}/complementary-evaluations",
        json={"application_ids": [at8[1]], "reason": "Voir à nouveau ce candidat"},
        headers=pipe.h["hr"],
    )
    assert r.status_code == 409
    assert stage_action(client, pipe, "close", "manager").status_code == 403  # only HR records it
    r = stage_action(client, pipe, "close", "hr")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "closed"
    assert r.json()["closure_kind"] == "completed"
    assert app_state(client, pipe, at8[0])["status"] == "hired"
    assert app_state(client, pipe, at8[1])["status"] == "rejected"
    assert app_state(client, pipe, at8[2])["status"] == "rejected"  # preselection, unchanged
    assert stage_action(client, pipe, "close", "hr").status_code in (409, 422)  # recorded exactly once
    tracking = client.get(f"/requests/{pipe.rid}/tracking", headers=pipe.h["manager"]).json()
    assert all(step["state"] == "done" for step in tracking["checklist"])


def test_refusal_then_hire_nobody(client, pipe, at8):
    _forwarded(client, pipe, [])
    d = _propose(client, pipe, "hr", apps=[at8[1]]).json()
    r = client.post(
        f"/requests/{pipe.rid}/decision/refuse",
        json={"version": d["version"], "reason": "Ce profil ne convient pas à l'équipe"},
        headers=pipe.h["manager"],
    )
    assert r.status_code == 200 and r.json()["status"] == "refused"
    r = _propose(client, pipe, "manager", kind="hire_nobody", apps=[at8[0]])
    assert r.status_code == 422  # hire nobody lists nobody
    r = _propose(client, pipe, "manager", kind="hire_nobody")
    assert r.status_code == 201
    assert _validate(client, pipe, "hr").json()["status"] == "validated"
    assert app_state(client, pipe, at8[0])["status"] == "evaluated"  # until HR records the decision
    assert stage_action(client, pipe, "close", "hr").status_code == 200
    assert app_state(client, pipe, at8[0])["status"] == "rejected"
    history = client.get(f"/requests/{pipe.rid}/decisions", headers=pipe.h["recruiter"]).json()
    assert [h["status"] for h in history] == ["refused", "validated"]


def test_complementary_evaluation_loop(client, pipe, at8, make_user, db):
    _forwarded(client, pipe, [at8[0], at8[1]])
    pending = _propose(client, pipe, "hr", apps=[at8[0]]).json()
    r = client.post(
        f"/requests/{pipe.rid}/complementary-evaluations",
        json={"application_ids": [at8[1]], "reason": "Un entretien manager est nécessaire"},
        headers=pipe.h["manager"],
    )
    assert r.status_code == 201, r.text
    assert r.json()[0]["status"] == "open"
    assert request_state(client, pipe)["stage"] == 7
    assert app_state(client, pipe, at8[1])["status"] == "shortlisted"
    # the pending decision was overtaken
    history = client.get(f"/requests/{pipe.rid}/decisions", headers=pipe.h["hr"]).json()
    assert history[0]["id"] == pending["id"] and history[0]["status"] == "superseded"
    told = set(
        db.scalars(
            select(Notification.user_id).where(Notification.kind == "complementary_evaluation")
        )
    )
    assert told == {pipe.evaluator.id, pipe.recruiter.id}
    # the new evaluation, then the loop back to stage 9 with round 2
    evaluate(at8[1], make_user(Role.ASSESSOR), {"Management": 4})
    assert _complete(client, pipe).status_code == 200
    s2 = client.post(f"/requests/{pipe.rid}/synthesis", headers=pipe.h["recruiter"]).json()
    assert s2["round"] == 2 and s2["summary"]  # pre-filled with round 1
    r = client.post(
        f"/requests/{pipe.rid}/synthesis/forward",
        json={"version": s2["version"]},
        headers=pipe.h["recruiter"],
    )
    assert r.status_code == 200
    ce = client.get(
        f"/requests/{pipe.rid}/complementary-evaluations", headers=pipe.h["evaluator"]
    ).json()
    assert ce[0]["status"] == "returned"
    assert len(client.get(f"/requests/{pipe.rid}/syntheses", headers=pipe.h["hr"]).json()) == 2
    assert _propose(client, pipe, "hr", apps=[at8[1]]).status_code == 201


# ---------------- cancellation ----------------


def test_manager_cancels_draft_and_hr_cancels_approved(client, pipe, make_user, auth):
    from tests.helpers import create_request

    draft = create_request(client, pipe.h["manager"])
    r = client.post(
        f"/requests/{draft['id']}/cancel",
        json={"version": draft["version"], "reason": "Budget gelé pour cette année"},
        headers=pipe.h["manager"],
    )
    assert r.status_code == 200
    assert r.json()["closure_kind"] == "cancelled"
    # the manager cannot cancel an approved recruitment; HR can
    r = client.post(
        f"/requests/{pipe.rid}/cancel",
        json={"version": pipe.req["version"], "reason": "Le poste est supprimé"},
        headers=pipe.h["manager"],
    )
    assert r.status_code == 409
    pipe.req = request_state(client, pipe)
    r = client.post(
        f"/requests/{pipe.rid}/cancel",
        json={"version": pipe.req["version"], "reason": "Le poste est supprimé"},
        headers=pipe.h["hr"],
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "closed"
    assert client.get("/public/postings").json()["items"] == []
    # recruiter cannot cancel
    r = client.post(
        f"/requests/{pipe.rid}/cancel",
        json={"version": 1, "reason": "Pas de raison valable"},
        headers=pipe.h["recruiter"],
    )
    assert r.status_code == 403


def test_cancel_refused_with_planned_interviews(client, pipe, make_user, db):
    apps = to_stage_7(client, pipe, 1)
    evaluate(apps[0], make_user(Role.ASSESSOR), {"SQL": 4})
    db.execute(update(Interview).values(status="confirmed"))
    db.commit()
    pipe.req = request_state(client, pipe)
    r = client.post(
        f"/requests/{pipe.rid}/cancel",
        json={"version": pipe.req["version"], "reason": "Le poste est supprimé"},
        headers=pipe.h["hr"],
    )
    assert r.status_code == 409 and r.json()["code"] == "interviews_pending"


def test_manager_hr_thread_notifies_and_keeps_the_version(client, pipe, db):
    """HR asks a question, the manager answers: both see the thread, tied to the request version,
    and each message notifies the other side."""
    path = f"/requests/{pipe.rid}/comments"
    r = client.post(path, json={"body": "Pouvez-vous préciser le lieu ?"}, headers=pipe.h["hr"])
    assert r.status_code == 201, r.text
    r = client.post(path, json={"body": "Alger, siège social."}, headers=pipe.h["manager"])
    assert r.status_code == 201, r.text
    thread = client.get(path, headers=pipe.h["manager"]).json()
    mine = [c for c in thread if c["kind"] == "comment"][-2:]
    assert [c["author_role"] for c in mine] == ["hr", "manager"]
    assert all(c["submission_no"] is not None for c in mine)
    kinds = set(db.scalars(select(Notification.kind).where(Notification.entity_ref == pipe.rid)))
    assert "request_comment" in kinds
    assert client.get(path, headers=pipe.h["recruiter"]).status_code == 403  # private to manager and HR
