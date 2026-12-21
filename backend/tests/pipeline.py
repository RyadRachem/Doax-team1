"""Shared world for stages 5-9, built through the API: an approved request at stage 5 (posting
and strategy approved), with a recruiter and an internal evaluator assigned."""

import io
from dataclasses import dataclass, field

import pytest
from reportlab.pdfgen import canvas

from app.models import Role, User
from tests.helpers import (
    POSTING_COMPLETE,
    approved_posting,
    approved_request,
    approved_strategy,
    assign,
)

SERVICE_KEY = {"X-API-Key": "test-service-key-test-service-key-0001"}


def make_pdf(*pages: str) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for text in pages:
        y = 800
        for line in text.split("\n"):
            c.drawString(50, y, line)
            y -= 16
        c.showPage()
    c.save()
    return buf.getvalue()


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


@dataclass
class Pipe:
    manager: User
    hr: User
    recruiter: User
    evaluator: User
    req: dict
    posting_id: str
    h: dict[str, dict] = field(default_factory=dict)

    @property
    def rid(self) -> str:
        return self.req["id"]


@pytest.fixture
def pipe(client, make_user, auth) -> Pipe:
    manager = make_user(Role.MANAGER)
    hr = make_user(Role.HR)
    recruiter = make_user(Role.RECRUITER)
    evaluator = make_user(Role.INTERNAL_EVALUATOR)
    mh, hh, rh = auth(manager), auth(hr), auth(recruiter)
    req = approved_request(client, mh, hh)
    assert assign(client, hh, recruiter, req, "recruiter").status_code == 201
    assert assign(client, hh, evaluator, req, "internal_evaluator").status_code == 201
    posting = approved_posting(client, rh, hh, req)
    assert POSTING_COMPLETE["required_documents"] == ["cv", "cover_letter"]
    approved_strategy(client, rh, hh, req)
    p = Pipe(manager, hr, recruiter, evaluator, req, posting["id"])
    p.h = {"manager": mh, "hr": hh, "recruiter": rh, "evaluator": auth(evaluator)}
    p.req = request_state(client, p)
    assert p.req["stage"] == 5
    return p


def request_state(client, p: Pipe) -> dict:
    r = client.get(f"/requests/{p.rid}", headers=p.h["hr"])
    assert r.status_code == 200, r.text
    return r.json()


def apply(client, posting_id: str, n: int = 1, *, cv: bytes | None = None, **over):
    data = {
        "full_name": f"Candidate {n}",
        "email": f"candidate{n}@example.org",
        "consent": "true",
        "document_types": ["cover_letter"],
        **over,
    }
    files = [
        ("cv", (f"cv{n}.pdf", cv or make_pdf(f"CV of candidate {n}"), "application/pdf")),
        ("documents", (f"letter{n}.pdf", make_pdf("Cover letter"), "application/pdf")),
    ]
    return client.post(f"/public/postings/{posting_id}/applications", data=data, files=files)


def applied(client, p: Pipe, n: int = 1, **kw) -> str:
    r = apply(client, p.posting_id, n, **kw)
    assert r.status_code == 201, r.text
    return r.json()["reference"]


def app_state(client, p: Pipe, app_id: str) -> dict:
    r = client.get(f"/applications/{app_id}", headers=p.h["recruiter"])
    assert r.status_code == 200, r.text
    return r.json()


def stage_action(client, p: Pipe, path: str, who: str = "recruiter"):
    p.req = request_state(client, p)
    return client.post(
        f"/requests/{p.rid}/{path}", json={"version": p.req["version"]}, headers=p.h[who]
    )


def decide(client, p: Pipe, app_id: str, action: str, why: str = "Profil conforme au besoin"):
    version = app_state(client, p, app_id)["version"]
    return client.post(
        f"/applications/{app_id}/{action}",
        json={"version": version, "justification": why},
        headers=p.h["recruiter"],
    )


def to_stage_7(client, p: Pipe, n_apps: int = 2) -> list[str]:
    """Receives n applications, shortlists all but the last one (rejected when n > 1)."""
    apps = [applied(client, p, i + 1) for i in range(n_apps)]
    assert stage_action(client, p, "preselection/start").status_code == 200
    for i, a in enumerate(apps):
        action = "reject" if n_apps > 1 and i == n_apps - 1 else "shortlist"
        assert decide(client, p, a, action).status_code == 200
    r = stage_action(client, p, "preselection/complete")
    assert r.status_code == 200, r.text
    return apps
