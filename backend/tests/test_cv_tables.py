"""Tables for the CV import contract (docs/request.schema.json) store the docs example."""

import json
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.models import (
    Application,
    Candidate,
    CandidateDocument,
    CvEducation,
    CvExperience,
    CvProfile,
    CvProject,
    CvSkillEvidence,
    JobPosting,
    RecruitmentRequest,
    Role,
)
from app.services.cv_profile import build_profile

EXAMPLE = Path(__file__).resolve().parents[2] / "docs" / "request.example.json"
SHA = "a" * 64


@pytest.fixture
def application(make_user, db):
    manager = make_user(Role.MANAGER)
    req = RecruitmentRequest(manager_id=manager.id, title="Data analyst")
    db.add(req)
    db.flush()
    posting = JobPosting(request_id=req.id, title="Data analyst", required_documents=["cv"])
    cand = Candidate(full_name="Demo Candidate", email="demo@example.org")
    db.add_all([posting, cand])
    db.flush()
    app = Application(candidate_id=cand.id, posting_id=posting.id)
    db.add(app)
    db.flush()
    doc = CandidateDocument(application_id=app.id, sha256=SHA, original_filename="cv.pdf")
    db.add(doc)
    db.commit()
    return app, doc


def profile_from(payload: dict, app: Application, doc: CandidateDocument) -> CvProfile:
    return build_profile(payload, app.id, doc)


def test_docs_example_fits_the_tables(application, db):
    app, doc = application
    payload = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    db.add(profile_from(payload, app, doc))
    db.commit()

    prof = db.scalar(select(CvProfile))
    assert prof.public_id.startswith("prof_")
    assert prof.document_language == "fr"
    assert prof.skills == ["Power BI", "SQL"]
    assert prof.education[0].qualification == "Master en informatique"
    assert prof.experiences[0].kind == "internship"
    assert (prof.experiences[0].start_date, prof.experiences[0].end_date) == ("2024-02", "2024-06")
    assert prof.projects[0].kind == "academic"
    assert [e.skill for e in prof.skill_evidence] == ["Power BI", "SQL"]
    assert prof.skill_evidence[1].confidence is None


def test_one_profile_per_application_and_document(application, db):
    app, doc = application
    payload = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    db.add(profile_from(payload, app, doc))
    db.commit()
    db.add(profile_from(payload, app, doc))
    with pytest.raises(IntegrityError, match="uq_cv_profiles_application_document"):
        db.commit()
    db.rollback()


@pytest.mark.parametrize(
    ("row", "constraint"),
    [
        (
            lambda pid: CvExperience(
                profile_id=pid,
                position=0,
                kind="job",
                title="x",
                responsibilities=[],
                technologies=[],
            ),
            "kind",
        ),
        (
            lambda pid: CvExperience(
                profile_id=pid,
                position=0,
                kind="unknown",
                title="x",
                start_date="2024-13",
                responsibilities=[],
                technologies=[],
            ),
            "start_date",
        ),
        (
            lambda pid: CvExperience(
                profile_id=pid,
                position=0,
                kind="unknown",
                title="x",
                end_date="now",
                responsibilities=[],
                technologies=[],
            ),
            "end_date",
        ),
        (
            lambda pid: CvSkillEvidence(
                profile_id=pid,
                position=0,
                skill="SQL",
                evidence_type="mentioned_only",
                page=0,
                chunk_id="c",
                quotation="q",
            ),
            "page",
        ),
        (
            lambda pid: CvSkillEvidence(
                profile_id=pid,
                position=0,
                skill="SQL",
                evidence_type="mentioned_only",
                page=1,
                chunk_id="c",
                quotation="q",
                confidence=1.5,
            ),
            "confidence",
        ),
        (
            lambda pid: CvProject(
                profile_id=pid, position=0, name="p", kind="hobby", technologies=[]
            ),
            "kind",
        ),
        (
            lambda pid: CvEducation(
                profile_id=pid, position=0, qualification="q", graduation_year=24
            ),
            "graduation_year",
        ),
    ],
)
def test_schema_rules_enforced_by_database(application, db, row, constraint):
    app, doc = application
    payload = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    prof = profile_from(payload, app, doc)
    db.add(prof)
    db.commit()
    db.add(row(prof.id))
    with pytest.raises(IntegrityError, match=constraint):
        db.commit()
    db.rollback()


def test_bad_sha256_rejected(application, db):
    app, _ = application
    db.add(CandidateDocument(application_id=app.id, sha256="0123ABC"))
    with pytest.raises(IntegrityError, match="sha256"):
        db.commit()
    db.rollback()


def test_deleting_profile_removes_its_lists(application, db):
    app, doc = application
    payload = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    db.add(profile_from(payload, app, doc))
    db.commit()
    db.delete(db.scalar(select(CvProfile)))
    db.commit()
    for model in (CvEducation, CvExperience, CvProject, CvSkillEvidence):
        assert db.scalar(select(func.count()).select_from(model)) == 0
