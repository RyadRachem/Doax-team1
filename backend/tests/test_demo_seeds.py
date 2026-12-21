"""The demo seeds leave a usable database: every seeded CV has its PDF in the document storage
(cahier: "les CV sont déjà disponibles et associés aux offres"), and they can run twice."""

import hashlib
import json
import sys
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.database import new_session
from app.models import Application, CandidateDocument, CvProfile, Role
from app.services import storage
from tests.pipeline import SERVICE_KEY

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def demo_env(monkeypatch):
    monkeypatch.setenv("SEED_DEMO_PASSWORD", "Demo-password-2026!")
    monkeypatch.setattr(sys, "argv", ["seed"])
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _run_seeds():
    from scripts import seed, seed_cv_demo, seed_evaluation_demo

    seed.main()
    seed_cv_demo.main()
    seed_evaluation_demo.main()


def test_seeded_cvs_have_stored_files_and_are_idempotent(demo_env, client, make_user, auth):
    _run_seeds()
    _run_seeds()  # second run changes nothing

    db = new_session()
    try:
        docs = list(db.scalars(select(CandidateDocument).order_by(CandidateDocument.id)))
        assert {d.public_id for d in docs} >= {"cv_demo_01_v1", "doc_demo_eval_5"}
        assert db.scalar(select(func.count()).select_from(CvProfile)) == 2
        for d in docs:
            data = storage.path_for(d.storage_key).read_bytes()
            assert data.startswith(b"%PDF")
            assert hashlib.sha256(data).hexdigest() == d.sha256
            assert d.size_bytes == len(data)
            profile = db.scalar(select(CvProfile).where(CvProfile.document_id == d.id))
            assert profile.document_sha256 == d.sha256
        demo = next(d for d in docs if d.public_id == "cv_demo_01_v1")
        app_public = db.scalar(
            select(func.min(CvProfile.application_id)).where(CvProfile.document_id == demo.id)
        )
        app_public = db.get(Application, app_public).public_id
    finally:
        db.close()

    # HR downloads the seeded CV through the API
    hr = auth(make_user(Role.HR))
    r = client.get(f"/applications/{app_public}/documents/cv_demo_01_v1/content", headers=hr)
    assert r.status_code == 200, r.text
    assert r.content.startswith(b"%PDF")

    # the extraction service finds it by digest and re-sending the example is "unchanged"
    payload = json.loads((ROOT / "docs" / "request.example.json").read_text("utf-8"))
    payload["document_sha256"] = demo.sha256
    r = client.get(f"/api/internal/documents?sha256={demo.sha256}", headers=SERVICE_KEY)
    assert r.status_code == 200 and r.json(), r.text
    r = client.post("/api/internal/candidates/import", json=payload, headers=SERVICE_KEY)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "unchanged"
