"""Search over the imported CV profiles (cahier: "le stockage, la recherche et la consultation des
documents", "plusieurs centaines de CV"). GET /requests/{id}/applications with CV filters."""

import copy
import json
from pathlib import Path

from app.models import Role
from tests.pipeline import SERVICE_KEY, app_state, applied, make_pdf

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = json.loads((ROOT / "docs" / "request.example.json").read_text(encoding="utf-8"))

DATA_CV = (
    "Amina - Oran\nCréation de tableaux de bord Power BI pour la banque.",
    "Projets\nProjet universitaire : analyse de ventes en SQL.",
)
DEV_CV = ("Yacine - Alger\nDéveloppement d'API en Python avec FastAPI et Docker.",)


def _import(client, pipe, app_id: str, profile: dict) -> None:
    cv = next(d for d in app_state(client, pipe, app_id)["documents"] if d["doc_type"] == "cv")
    payload = copy.deepcopy(EXAMPLE)
    payload.update(application_id=app_id, document_id=cv["id"], document_sha256=cv["sha256"])
    payload["profile"].update(profile)
    r = client.post("/api/internal/candidates/import", json=payload, headers=SERVICE_KEY)
    assert r.status_code == 201, r.text


def _corpus(client, pipe) -> dict[str, str]:
    """data: Power BI/SQL, fr+en, 30 months. dev: Python/Docker, en, 6 months. raw: no import."""
    data = applied(client, pipe, 1, cv=make_pdf(*DATA_CV))
    dev = applied(client, pipe, 2, cv=make_pdf(*DEV_CV))
    raw = applied(client, pipe, 3)
    _import(client, pipe, data, {"estimated_experience_months": 30})
    _import(
        client,
        pipe,
        dev,
        {
            "skills": ["Python"],
            "technologies": ["Docker", "FastAPI"],
            "languages": ["anglais"],
            "estimated_experience_months": 6,
            "experiences": [
                {
                    "kind": "employment",
                    "title": "Développeur backend",
                    "organization": "Startup Exemple",
                    "start": "2024-01",
                    "end": "2024-07",
                    "responsibilities": ["Conception d'API REST"],
                    "technologies": ["Docker"],
                }
            ],
            "projects": [],
            "skill_evidence": [
                {
                    "skill": "Python",
                    "evidence_type": "professional_project",
                    "page": 1,
                    "chunk_id": "p1-01",
                    "quotation": "Développement d'API en Python avec FastAPI et Docker.",
                }
            ],
        },
    )
    return {"data": data, "dev": dev, "raw": raw}


def _search(client, pipe, who="recruiter", **params):
    r = client.get(f"/requests/{pipe.rid}/applications", params=params, headers=pipe.h[who])
    assert r.status_code == 200, r.text
    return r.json()


def _ids(page) -> list[str]:
    return [i["id"] for i in page["items"]]


def test_list_shows_profile_summary_without_filters(client, pipe):
    c = _corpus(client, pipe)
    page = _search(client, pipe)
    assert page["total"] == 3
    by_id = {i["id"]: i for i in page["items"]}
    assert by_id[c["data"]]["skills"] == ["Power BI", "SQL"]
    assert by_id[c["data"]]["estimated_experience_months"] == 30
    assert by_id[c["raw"]]["skills"] == [] and by_id[c["raw"]]["matches"] == []


def test_skill_filter_is_case_insensitive_and_cites_evidence(client, pipe):
    c = _corpus(client, pipe)
    page = _search(client, pipe, skill="power bi")
    assert _ids(page) == [c["data"]] and page["total"] == 1
    (match,) = page["items"][0]["matches"]
    assert match["skill"] == "Power BI"
    assert match["page"] == 1
    assert match["quotation"] == "Création de tableaux de bord Power BI pour la banque."


def test_technology_filter_reads_profile_and_experiences(client, pipe):
    c = _corpus(client, pipe)
    assert _ids(_search(client, pipe, technology="DOCKER")) == [c["dev"]]
    assert _ids(_search(client, pipe, technology="sql")) == [c["data"]]
    assert _ids(_search(client, pipe, technology="Kubernetes")) == []


def test_language_filter_with_accents(client, pipe):
    c = _corpus(client, pipe)
    assert set(_ids(_search(client, pipe, language="Anglais"))) == {c["data"], c["dev"]}
    assert _ids(_search(client, pipe, language="FRANÇAIS")) == [c["data"]]


def test_minimum_experience(client, pipe):
    c = _corpus(client, pipe)
    assert _ids(_search(client, pipe, min_experience_months=12)) == [c["data"]]
    assert set(_ids(_search(client, pipe, min_experience_months=6))) == {c["data"], c["dev"]}


def test_text_search_over_quotations_titles_and_responsibilities(client, pipe):
    c = _corpus(client, pipe)
    page = _search(client, pipe, q="tableaux de bord")
    assert _ids(page) == [c["data"]]
    assert "tableaux de bord" in page["items"][0]["matches"][0]["quotation"]
    assert _ids(_search(client, pipe, q="développeur")) == [c["dev"]]  # experience title
    assert _ids(_search(client, pipe, q="api rest")) == [c["dev"]]  # responsibility
    assert _ids(_search(client, pipe, q="ventes")) == [c["data"]]  # project name / quotation


def test_contact_fields_are_never_searchable(client, pipe):
    _corpus(client, pipe)
    assert _search(client, pipe, q="candidate1@example.org")["total"] == 0
    assert _search(client, pipe, q="Candidate 1")["total"] == 0
    assert _search(client, pipe, q="Oran")["total"] == 0  # contact city


def test_wildcards_are_literal(client, pipe):
    _corpus(client, pipe)
    assert _search(client, pipe, q="%%")["total"] == 0
    assert _search(client, pipe, q="__")["total"] == 0


def test_filters_combine_and_sort_by_experience(client, pipe):
    c = _corpus(client, pipe)
    assert _ids(_search(client, pipe, language="anglais", min_experience_months=12)) == [c["data"]]
    assert _ids(_search(client, pipe, sort="-experience")) == [c["data"], c["dev"], c["raw"]]
    assert _ids(_search(client, pipe, sort="-received_at")) == [c["raw"], c["dev"], c["data"]]


def test_search_respects_scope_and_validation(client, pipe, make_user, auth):
    _corpus(client, pipe)
    outsider = auth(make_user(Role.RECRUITER))
    r = client.get(f"/requests/{pipe.rid}/applications?skill=SQL", headers=outsider)
    assert r.status_code == 404
    other_manager = auth(make_user(Role.MANAGER))
    r = client.get(f"/requests/{pipe.rid}/applications?skill=SQL", headers=other_manager)
    assert r.status_code == 404
    assert _search(client, pipe, "manager", skill="sql")["total"] == 1  # owner manager reads
    r = client.get(
        f"/requests/{pipe.rid}/applications?min_experience_months=-1", headers=pipe.h["recruiter"]
    )
    assert r.status_code == 422
    r = client.get(f"/requests/{pipe.rid}/applications?q=a", headers=pipe.h["recruiter"])
    assert r.status_code == 422
