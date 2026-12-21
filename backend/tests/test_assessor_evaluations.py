"""Assessor: own interviews only (404), preparation with only my skills, draft autosave,
submission validation and locking, CV access window, availability rules."""

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.models import (
    Application,
    AuditLog,
    Candidate,
    CandidateDocument,
    CvProfile,
)
from tests.stage7 import at, move_to_past, planned, w  # noqa: F401


@pytest.fixture
def two(client, w):  # noqa: F811
    """Interview 1 (Candidat 1): Amel on archi, Chafia on bdd. Interview 2 (Candidat 2): Brahim."""
    iv1 = planned(client, w, 0, at(w.day, 10), [("archi", "amel"), ("bdd", "chafia")])
    iv2 = planned(client, w, 1, at(w.day, 14), [("bdd", "brahim")])
    return iv1, iv2


def _url(iv, suffix=""):
    return f"/assessor/interviews/{iv['id']}{suffix}"


def test_assessor_sees_only_his_interviews(client, w, two):  # noqa: F811
    iv1, iv2 = two
    mine = client.get("/assessor/interviews", headers=w.h["amel"]).json()
    assert [i["id"] for i in mine["items"]] == [iv1["id"]]
    item = mine["items"][0]
    assert item["candidate_name"] == "Candidat 1"
    assert [s["label"] for s in item["my_skills"]] == ["Architecture logicielle"]
    assert item["my_evaluation_status"] == "none"
    # Outside my scope the interview does not exist for me.
    assert client.get(_url(iv2), headers=w.h["amel"]).status_code == 404
    assert client.get(_url(iv2, "/evaluation"), headers=w.h["amel"]).status_code == 404
    assert client.get(_url(iv2, "/cv"), headers=w.h["amel"]).status_code == 404
    assert client.get("/assessor/interviews/int_nope", headers=w.h["amel"]).status_code == 404
    assert client.get("/assessor/interviews?when=past", headers=w.h["amel"]).json()["total"] == 0
    # other roles cannot use the assessor space
    assert client.get("/assessor/interviews", headers=w.h["ie"]).status_code == 403


def test_preparation_shows_only_my_skills_and_offer(client, w, two):  # noqa: F811
    iv1, _ = two
    prep = client.get(_url(iv1), headers=w.h["chafia"]).json()
    assert [s["label"] for s in prep["interview"]["my_skills"]] == ["Bases de données"]
    assert prep["offer"]["title"] == "Ingénieur logiciel"
    assert prep["offer"]["qualifications"] == "Master informatique"
    assert prep["candidate"]["full_name"] == "Candidat 1"
    assert prep["cv_available"] is False  # no CV uploaded in this world


def _fill(client, w, iv, who, version=0, **over):  # noqa: F811
    body = {"version": version, "scores": [], **over}
    return client.put(_url(iv, "/evaluation"), json=body, headers=w.h[who])


def test_draft_autosave_and_versioning(client, w, two):  # noqa: F811
    iv1, _ = two
    ev = client.get(_url(iv1, "/evaluation"), headers=w.h["amel"]).json()
    assert ev["status"] == "none" and ev["version"] == 0
    assert [s["skill_label"] for s in ev["scores"]] == ["Architecture logicielle"]
    r = _fill(client, w, iv1, "amel", scores=[{"skill_id": w.sid("archi"), "score": 4}])
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["status"] == "draft" and d["version"] == 1 and d["scores"][0]["score"] == 4
    r = _fill(
        client,
        w,
        iv1,
        "amel",
        version=1,
        general_assessment="Solide",
        scores=[{"skill_id": w.sid("archi"), "observation": "Bonne vision"}],
    )
    d = r.json()
    assert d["scores"][0] == {
        "skill_id": w.sid("archi"),
        "skill_label": "Architecture logicielle",
        "score": 4,
        "observation": "Bonne vision",
    }
    assert d["general_assessment"] == "Solide"
    stale = _fill(client, w, iv1, "amel", version=1)
    assert stale.status_code == 409 and stale.json()["code"] == "stale_version"
    other_skill = _fill(
        client, w, iv1, "amel", version=2, scores=[{"skill_id": w.sid("bdd"), "score": 3}]
    )
    assert other_skill.status_code == 422
    assert other_skill.json()["details"] == [
        {"path": "body.scores.0.skill_id", "code": "not_your_skill"}
    ]
    bad = _fill(
        client, w, iv1, "amel", version=2, scores=[{"skill_id": w.sid("archi"), "score": 6}]
    )
    assert bad.status_code == 422


def test_submission_rules_and_lock(client, w, two, db, mail):  # noqa: F811
    iv1, _ = two
    _fill(client, w, iv1, "amel", scores=[{"skill_id": w.sid("archi"), "score": 4}])
    early = client.post(_url(iv1, "/evaluation/submit"), json={"version": 1}, headers=w.h["amel"])
    assert early.status_code == 409 and early.json()["code"] == "interview_not_started"

    move_to_past(iv1["id"])
    incomplete = client.post(
        _url(iv1, "/evaluation/submit"), json={"version": 1}, headers=w.h["amel"]
    )
    assert incomplete.status_code == 422
    assert incomplete.json()["details"] == [
        {"path": f"scores.{w.sid('archi')}.observation", "code": "required"}
    ]
    _fill(
        client,
        w,
        iv1,
        "amel",
        version=1,
        recommendation="favorable",
        scores=[{"skill_id": w.sid("archi"), "observation": "Très bon"}],
    )
    ok = client.post(_url(iv1, "/evaluation/submit"), json={"version": 2}, headers=w.h["amel"])
    assert ok.status_code == 200, ok.text
    ev = ok.json()
    assert ev["status"] == "submitted" and ev["read_only"] is True and ev["score"] == "4.00"
    assert db.scalar(select(AuditLog).where(AuditLog.action == "evaluation_submitted"))

    # read-only afterwards, but still readable
    again = _fill(client, w, iv1, "amel", version=3)
    assert again.status_code == 409 and again.json()["code"] == "evaluation_submitted"
    assert client.get(_url(iv1, "/evaluation"), headers=w.h["amel"]).json()["status"] == "submitted"

    # interview held, not evaluated until Chafia submits
    status = client.get(f"/evaluation/interviews/{iv1['id']}", headers=w.h["ie"]).json()
    assert status["status"] == "held"
    assert (status["evaluations_submitted"], status["evaluations_expected"]) == (1, 2)
    _fill(
        client,
        w,
        iv1,
        "chafia",
        scores=[{"skill_id": w.sid("bdd"), "score": 3, "observation": "Ok"}],
    )
    client.post(_url(iv1, "/evaluation/submit"), json={"version": 1}, headers=w.h["chafia"])
    status = client.get(f"/evaluation/interviews/{iv1['id']}", headers=w.h["ie"]).json()
    assert status["status"] == "evaluated"
    app_status = db.scalar(select(Application.status).where(Application.id == w.apps[0].id))
    assert app_status == "evaluated"


def test_score_is_the_mean_of_the_notes(client, w):  # noqa: F811
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "djamel"), ("com", "djamel")])
    move_to_past(iv["id"])
    _fill(
        client,
        w,
        iv,
        "djamel",
        scores=[
            {"skill_id": w.sid("archi"), "score": 4, "observation": "a"},
            {"skill_id": w.sid("com"), "score": 3, "observation": "b"},
        ],
    )
    ev = client.post(
        _url(iv, "/evaluation/submit"), json={"version": 1}, headers=w.h["djamel"]
    ).json()
    assert ev["score"] == "3.50"


def test_submitted_evaluations_are_immutable_in_the_database(client, w, db):  # noqa: F811
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    move_to_past(iv["id"])
    _fill(
        client, w, iv, "amel", scores=[{"skill_id": w.sid("archi"), "score": 5, "observation": "x"}]
    )
    client.post(_url(iv, "/evaluation/submit"), json={"version": 1}, headers=w.h["amel"])
    for stmt in (
        "UPDATE evaluations SET general_assessment = 'tampered'",
        "DELETE FROM evaluations",
        "UPDATE evaluation_scores SET score = 1",
        "DELETE FROM evaluation_scores",
    ):
        with pytest.raises(DBAPIError, match="immutable"):
            db.execute(text(stmt))
        db.rollback()


def _add_cv(db, app_idx, w):  # noqa: F811
    app = db.get(Application, w.apps[app_idx].id)
    doc = CandidateDocument(
        application_id=app.id,
        sha256="b" * 64,
        original_filename="cv.pdf",
        content_type="application/pdf",
    )
    db.add(doc)
    db.flush()
    db.add(
        CvProfile(
            application_id=app.id,
            document_id=doc.id,
            document_sha256="b" * 64,
            document_language="fr",
            contact={"email": "secret@example.org"},
            skills=["Java"],
            technologies=["Spring"],
            certifications=[],
            languages=["fr"],
            quality_flags=[],
            payload_hash="c" * 64,
        )
    )
    db.commit()


def test_cv_access_ends_with_the_submission(client, w, db):  # noqa: F811
    _add_cv(db, 0, w)
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    prep = client.get(_url(iv), headers=w.h["amel"]).json()
    assert prep["cv_available"] is True and prep["candidate"]["skills"] == ["Java"]
    cv = client.get(_url(iv, "/cv"), headers=w.h["amel"])
    assert cv.status_code == 200
    assert cv.json()["profile"]["skills"] == ["Java"]
    assert "contact" not in cv.json()["profile"]  # restricted contact data never shown
    move_to_past(iv["id"])
    _fill(
        client, w, iv, "amel", scores=[{"skill_id": w.sid("archi"), "score": 5, "observation": "x"}]
    )
    client.post(_url(iv, "/evaluation/submit"), json={"version": 1}, headers=w.h["amel"])
    after = client.get(_url(iv, "/cv"), headers=w.h["amel"])
    assert after.status_code == 403 and after.json()["code"] == "cv_access_ended"
    prep = client.get(_url(iv), headers=w.h["amel"]).json()
    assert prep["cv_available"] is False and prep["candidate"] is None


def test_availability_add_overlap_and_in_use(client, w):  # noqa: F811
    h = w.h["amel"]
    slots = client.get("/assessor/availabilities", headers=h).json()
    assert len(slots) == 2
    overlap = client.post(
        "/assessor/availabilities",
        json={"starts_at": at(w.day, 16).isoformat(), "ends_at": at(w.day, 18).isoformat()},
        headers=h,
    )
    assert overlap.status_code == 409 and overlap.json()["code"] == "availability_overlap"
    bad = client.post(
        "/assessor/availabilities",
        json={"starts_at": at(w.day, 18).isoformat(), "ends_at": at(w.day, 17).isoformat()},
        headers=h,
    )
    assert bad.status_code == 422

    planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    day_slot = next(
        s
        for s in client.get("/assessor/availabilities", headers=h).json()
        if s["starts_at"].startswith(w.day.isoformat())
    )
    assert day_slot["used_by_interviews"] == 1
    r = client.delete(f"/assessor/availabilities/{day_slot['id']}", headers=h)
    assert r.status_code == 409 and r.json()["code"] == "availability_in_use"
    shrink = client.put(
        f"/assessor/availabilities/{day_slot['id']}",
        json={"starts_at": at(w.day, 12).isoformat(), "ends_at": at(w.day, 17).isoformat()},
        headers=h,
    )
    assert shrink.status_code == 409
    ok = client.put(
        f"/assessor/availabilities/{day_slot['id']}",
        json={"starts_at": at(w.day, 9).isoformat(), "ends_at": at(w.day, 12).isoformat()},
        headers=h,
    )
    assert ok.status_code == 200
    free = next(
        s
        for s in client.get("/assessor/availabilities", headers=h).json()
        if s["starts_at"].startswith(w.day2.isoformat())
    )
    assert client.delete(f"/assessor/availabilities/{free['id']}", headers=h).status_code == 204
    # someone else's slot
    other = client.get("/assessor/availabilities", headers=w.h["chafia"]).json()[0]
    assert client.delete(f"/assessor/availabilities/{other['id']}", headers=h).status_code == 403


def test_candidate_contact_is_not_exposed(client, w, db):  # noqa: F811
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    prep = client.get(_url(iv), headers=w.h["amel"]).text
    email = db.scalar(select(Candidate.email).where(Candidate.id == w.candidates[0].id))
    assert email not in prep
