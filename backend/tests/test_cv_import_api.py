"""POST /api/internal/candidates/import and the document lookups for the extraction service."""

import copy
import json
from pathlib import Path

from sqlalchemy import func, select

from app.models import AuditLog, Candidate, CvProfile
from tests.pipeline import SERVICE_KEY, app_state, applied, make_pdf

ROOT = Path(__file__).resolve().parents[2]
CV_TEXT = (
    "Demo Candidate - Oran\nCréation de tableaux de bord Power BI pour la banque.",
    "Projets\nProjet universitaire : analyse de ventes en SQL.",
)


def _setup(client, pipe):
    app_id = applied(client, pipe, 1, cv=make_pdf(*CV_TEXT))
    cv = next(d for d in app_state(client, pipe, app_id)["documents"] if d["doc_type"] == "cv")
    payload = json.loads((ROOT / "docs" / "request.example.json").read_text(encoding="utf-8"))
    payload.update(application_id=app_id, document_id=cv["id"], document_sha256=cv["sha256"])
    return app_id, cv, payload


def _import(client, payload, headers=SERVICE_KEY):
    return client.post("/api/internal/candidates/import", json=payload, headers=headers)


def test_example_copies_match_docs():
    for name in ("request", "response"):
        copy_ = ROOT / "backend" / "app" / "contracts" / f"cv_import_{name}.example.json"
        docs = ROOT / "docs" / f"{name}.example.json"
        assert json.loads(copy_.read_text("utf-8")) == json.loads(docs.read_text("utf-8"))


def test_contract_copy_matches_docs():
    app_copy = ROOT / "backend" / "app" / "contracts" / "cv_import_request.schema.json"
    docs = ROOT / "docs" / "request.schema.json"
    assert json.loads(app_copy.read_text("utf-8")) == json.loads(docs.read_text("utf-8"))


def test_import_then_identical_reimport(client, pipe, db):
    app_id, cv, payload = _setup(client, pipe)
    r = _import(client, payload)
    assert r.status_code == 201, r.text
    receipt = r.json()
    assert receipt["status"] == "imported"
    assert receipt["application_id"] == app_id
    assert receipt["document_id"] == cv["id"]
    assert receipt["job_id"] == pipe.posting_id
    r = _import(client, payload)
    assert r.status_code == 200
    assert r.json() == {**receipt, "status": "unchanged"}
    assert db.scalar(select(func.count()).select_from(CvProfile)) == 1
    # the profile shows on the application
    summary = app_state(client, pipe, app_id)["cv_profile"]
    assert summary["skills"] == ["Power BI", "SQL"]
    # verified contact fields are kept: the candidate's name stays the one he typed
    assert db.scalar(select(Candidate.full_name)) == "Candidate 1"


def test_changed_extraction_is_a_conflict_without_overwrite(client, pipe, db):
    _app, _cv, payload = _setup(client, pipe)
    assert _import(client, payload).status_code == 201
    changed = copy.deepcopy(payload)
    changed["profile"]["skills"] = ["Power BI", "SQL", "Python"]
    r = _import(client, changed)
    assert r.status_code == 409
    assert r.json()["code"] == "profile_conflict"
    assert db.scalar(select(CvProfile.skills)) == ["Power BI", "SQL"]
    # recorded even though the request rolled back
    assert db.scalar(select(AuditLog.id).where(AuditLog.action == "profile_conflict"))


def test_digest_mismatch_and_unknown_association(client, pipe, db):
    _app, _cv, payload = _setup(client, pipe)
    r = _import(client, {**payload, "document_sha256": "0" * 64})
    assert r.status_code == 409 and r.json()["code"] == "digest_mismatch"
    other = applied(client, pipe, 2)
    r = _import(client, {**payload, "application_id": other})
    assert r.status_code == 404
    assert db.scalar(select(func.count()).select_from(CvProfile)) == 0


def test_payload_validation_reports_paths_not_values(client, pipe):
    _app, _cv, payload = _setup(client, pipe)
    bad = copy.deepcopy(payload)
    bad["profile"]["contact"]["birth_date"] = "1999-01-01"  # unexpected key
    r = _import(client, bad)
    assert r.status_code == 422
    assert "1999" not in r.text
    assert {"path": "profile.contact", "code": "additionalProperties"} in r.json()["details"]
    # a missing optional value is accepted
    ok = copy.deepcopy(payload)
    del ok["profile"]["stated_seniority"]
    assert _import(client, ok).status_code == 201


def test_quotation_must_be_on_its_page(client, pipe, db):
    _app, _cv, payload = _setup(client, pipe)
    payload["profile"]["skill_evidence"][1]["page"] = 1  # the SQL quote is on page 2
    r = _import(client, payload)
    assert r.status_code == 422
    assert r.json()["details"] == [
        {"path": "profile.skill_evidence.1.quotation", "code": "quote_not_found"}
    ]
    assert db.scalar(select(func.count()).select_from(CvProfile)) == 0


def test_service_key_required(client, pipe):
    _app, cv, payload = _setup(client, pipe)
    assert _import(client, payload, headers={}).status_code == 401
    assert _import(client, payload, headers={"X-API-Key": "x" * 40}).status_code == 401
    # a user token is not a service key
    assert _import(client, payload, headers=pipe.h["hr"]).status_code == 401
    r = client.get(f"/api/internal/documents?sha256={cv['sha256']}", headers=SERVICE_KEY)
    assert r.status_code == 200
    assert r.json()[0]["document_id"] == cv["id"]
    r = client.get(f"/api/internal/documents/{cv['id']}/content", headers=SERVICE_KEY)
    assert r.status_code == 200 and r.content.startswith(b"%PDF-")
    assert client.get(f"/api/internal/documents/{cv['id']}/content").status_code == 401
