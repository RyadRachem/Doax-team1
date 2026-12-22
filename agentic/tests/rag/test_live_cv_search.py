"""Live CV evidence search: the recruiter indexes the CVs the backend authorizes, then searches them through
the guarded evidence API mounted on the main app. Fictional PDFs, a simulated backend, a tiny local encoder."""
from time import time

import httpx
import numpy as np
import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.roles.backend import RoleBackend

AUTH = {"Authorization": "Bearer fictional-token"}


class KeywordEncoder:
    """Deterministic stand-in for E5: one dimension per known word."""
    WORDS = ("sql", "python", "rapport", "tableau")

    def embed(self, texts, *, query=False):
        rows = [[float(w in t.casefold()) for w in self.WORDS] + [0.01] for t in texts]
        return np.array(rows, dtype="float32")


def pdf(*lines):
    with pymupdf.open() as doc:
        doc.new_page().insert_text((30, 60), "\n".join(lines))
        return doc.tobytes(no_new_id=True)


SQL_CV = pdf("Expérience professionnelle", "Développement de rapports SQL pour des clients en entreprise.")
INTERN_CV = pdf("Expérience professionnelle", "Stage en entreprise, développement d'un tableau de bord Python.")


class FakeBackend:
    def __init__(self):
        self.me = {"id": "u1", "role": "recruiter", "must_change_password": False}
        self.scopes = {
            "R1": ["A1", "A2", "A3", "A4"],
            "R2": ["A5"],  # the same person applied to another job with the same file: a separate document
        }
        self.user_in_scope = "u1"
        self.docs = {
            "A1": [("D1", "application/pdf", "cv.pdf", SQL_CV)],
            "A2": [("D2", "application/pdf", "cv.pdf", INTERN_CV)],
            "A3": [("D3", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "cv.docx", b"PK")],
            "A4": [],
            "A5": [("D5", "application/pdf", "cv.pdf", SQL_CV)],
        }
        self.downloads = []

    def __call__(self, request):
        assert request.headers["authorization"] == AUTH["Authorization"]
        path = request.url.path
        if path == "/auth/me":
            return httpx.Response(200, json=self.me)
        if path.endswith("/agent-access"):
            rid = path.split("/")[2]
            return httpx.Response(200, json=dict(
                request_id=rid, user_id=self.user_in_scope, role="recruiter", stage="screening",
                expires_at=int(time()) + 300, authorized_ids=self.scopes[rid],
                allowed_skills=["Gestion de projet", "Python", "SQL"], tools=["search_cvs", "why_not"]))
        parts = path.strip("/").split("/")
        if parts[0] == "applications" and len(parts) == 2:
            from hashlib import sha256
            return httpx.Response(200, json={"id": parts[1], "full_name": "Fictional", "documents": [
                {"id": d, "doc_type": "cv", "content_type": t, "original_filename": n,
                 "sha256": sha256(data).hexdigest()} for d, t, n, data in self.docs[parts[1]]]})
        if parts[0] == "applications" and parts[-1] == "content":
            self.downloads.append(parts[3])
            data = next(x for d, _, _, x in self.docs[parts[1]] if d == parts[3])
            return httpx.Response(200, content=data, headers={"content-type": "application/pdf"})
        return httpx.Response(404)


@pytest.fixture
def live(tmp_path):
    fake = FakeBackend()
    settings = Settings(sqlite_path=str(tmp_path / "agent.db"), backend_mode="mock", groq_api_key="",
                        cv_search_root=str(tmp_path / "live-cv"))
    app = create_app(settings=settings, auth_backend=RoleBackend(transport=httpx.MockTransport(fake)),
                     encoder_factory=KeywordEncoder)
    with TestClient(app) as client:
        yield client, fake


def search(client, question, request_id="R1", tool="search_cvs", application_id=None):
    body = {"request_id": request_id, "question": question, "tool": tool}
    if application_id:
        body["application_id"] = application_id
    return client.post("/evidence/agent/evidence", json=body, headers=AUTH)


def test_index_then_search_with_cited_evidence_kinds(live):
    client, fake = live
    assert client.get("/health").json()["cv_search_enabled"] is True

    status = client.get("/cv-search/R1", headers=AUTH).json()
    assert status["tools"] == ["search_cvs", "why_not"]
    assert status["searchable_skills"] == ["Python", "SQL"]  # "Gestion de projet" is not recognized by the search
    assert all(a["documents"] == [] for a in status["applications"])

    out = client.post("/cv-search/R1/sync", headers=AUTH).json()
    assert out["summary"] == {"indexed": 2, "unchanged": 0, "failed": 1, "no_cv": 1}
    states = {a["application_id"]: a["documents"] for a in out["applications"]}
    assert states["A3"][0]["status"] == "failed" and states["A3"][0]["reason"] == "unsupported_format"
    assert states["A4"] == []

    again = client.post("/cv-search/R1/sync", headers=AUTH).json()
    assert again["summary"]["unchanged"] == 2 and fake.downloads.count("D1") == 1  # not downloaded twice

    found = search(client, "Qui a utilisé SQL ?").json()
    a1 = next(r for r in found["results"] if r["application_id"] == "A1")
    check = a1["checks"][0]
    assert check["skill"] == "SQL" and check["status"] == "met" and check["evidence_kind"] == "professional"
    assert "SQL" in check["citation"]["quotation"] and check["citation"]["page"] == 1
    assert all(r["application_id"] in {"A1", "A2", "A3", "A4"} for r in found["results"])

    python = search(client, "Qui a utilisé Python ?").json()
    a2 = next(r for r in python["results"] if r["application_id"] == "A2")
    assert a2["checks"][0]["evidence_kind"] == "internship"

    # Undocumented is not absent: why_not reports the CV gap, with the explanation that says so.
    gap = search(client, "Pourquoi Python manque pour ce poste ?", tool="why_not", application_id="A1").json()
    assert gap["results"][0]["checks"][0]["status"] == "missing"
    assert "pas les capacités" in gap["answer"]
    # A skill outside the job is refused.
    assert search(client, "Qui a utilisé Docker ?").status_code == 400


def test_scope_comes_from_the_backend_on_every_call(live):
    client, fake = live
    client.post("/cv-search/R1/sync", headers=AUTH)
    client.post("/cv-search/R2/sync", headers=AUTH)

    # Same file for another job: indexed separately, and each job only sees its own application.
    r2 = search(client, "Qui a utilisé SQL ?", request_id="R2").json()
    assert [r["application_id"] for r in r2["results"]] == ["A5"]
    r1 = search(client, "Qui a utilisé SQL ?").json()
    assert "A5" not in {r["application_id"] for r in r1["results"]}

    # Access withdrawn by the backend: the next search no longer returns that CV.
    fake.scopes["R1"] = ["A2"]
    assert "A1" not in {r["application_id"] for r in search(client, "Qui a utilisé SQL ?").json()["results"]}

    # Scope issued for someone else, or a role without CV search: refused.
    fake.user_in_scope = "someone-else"
    assert client.post("/cv-search/R1/sync", headers=AUTH).status_code == 403
    assert search(client, "Qui a utilisé SQL ?").status_code == 403
    assert client.get("/cv-search/R1", headers={}).status_code == 401


def test_manager_cannot_use_cv_search(live):
    client, fake = live
    fake.me = {"id": "m1", "role": "manager", "must_change_password": False}
    assert client.get("/cv-search/R1", headers=AUTH).status_code == 403


def test_disabled_without_a_root(tmp_path):
    settings = Settings(sqlite_path=str(tmp_path / "agent.db"), backend_mode="mock", groq_api_key="")
    with TestClient(create_app(settings=settings)) as client:
        assert client.get("/health").json()["cv_search_enabled"] is False
        assert client.get("/cv-search/R1", headers=AUTH).status_code == 503
