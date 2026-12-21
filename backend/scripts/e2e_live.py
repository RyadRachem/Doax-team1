"""Live end-to-end run of the nine stages against a running stack (docker compose up).

Creates its own users through HR (unique per run, so it can be run again), reads the candidate's
invitation e-mail in Mailpit, and exits non-zero on the first failure, naming the step.

The interview must have taken place before assessors can submit: the script shifts the
interview slot into the past directly in PostgreSQL (DATABASE_URL), as the tests do.

Usage (from backend/, with the venv):
    python scripts/e2e_live.py
Environment (defaults in brackets; HR credentials and DATABASE_URL fall back to backend/.env):
    BASE_URL [http://localhost:8000]   MAILPIT_URL [http://localhost:8025]
    E2E_HR_EMAIL / E2E_HR_PASSWORD     DATABASE_URL (host side, port 5433)
    E2E_SERVICE_KEY  optional: also runs the CV import through /api/internal
"""

import io
import json
import os
import re
import secrets
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import psycopg
from reportlab.pdfgen import canvas

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.services.scheduling import WORKING_DAYS, business_tz  # noqa: E402
from tests.helpers import GRID, POSTING_COMPLETE, full_request  # noqa: E402


def env_file() -> dict[str, str]:
    out = {}
    path = BACKEND / ".env"
    if path.is_file():
        for line in path.read_text("utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    return out


ENV = env_file()
BASE = os.environ.get("BASE_URL", "http://localhost:8000").rstrip("/")
MAILPIT = os.environ.get("MAILPIT_URL", "http://localhost:8025").rstrip("/")
HR_EMAIL = os.environ.get("E2E_HR_EMAIL") or ENV.get("FIRST_HR_EMAIL", "")
HR_PASSWORD = os.environ.get("E2E_HR_PASSWORD") or ENV.get("FIRST_HR_PASSWORD", "")
DB_URL = (os.environ.get("DATABASE_URL") or ENV.get("DATABASE_URL", "")).replace(
    "postgresql+psycopg://", "postgresql://"
)
SERVICE_KEY = os.environ.get("E2E_SERVICE_KEY", "")
RUN = secrets.token_hex(3)
STEP = "start"
http = httpx.Client(base_url=BASE, timeout=30)


class Failed(Exception):
    pass


def step(name: str) -> None:
    global STEP
    STEP = name
    print(f"  - {name}")


def call(method: str, path: str, expect: int = 200, headers=None, **kw):
    r = http.request(method, path, headers=headers, **kw)
    if r.status_code != expect:
        raise Failed(f"{method} {path} -> {r.status_code} (expected {expect}): {r.text[:400]}")
    return r.json() if r.content and "json" in r.headers.get("content-type", "") else r


def bearer(tokens: dict) -> dict:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def pdf(*pages: str) -> bytes:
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


def new_user(hr: dict, key: str, name: str, role: str) -> tuple[str, dict]:
    email = f"e2e-{RUN}-{key}@doxa.test"
    created = call(
        "POST", "/users", 201, hr, json={"full_name": name, "email": email, "role": role}
    )
    tokens = call(
        "POST", "/auth/login", json={"email": email, "password": created["temporary_password"]}
    )
    fresh = call(
        "POST",
        "/auth/change-password",
        headers=bearer(tokens),
        json={
            "current_password": created["temporary_password"],
            "new_password": f"E2e-{RUN}-{key}-Password!",
        },
    )
    return created["id"], bearer(fresh)


def versioned(path: str, h: dict, body: dict | None = None, expect: int = 200, get=None):
    cur = call("GET", get or path.rsplit("/", 1)[0], headers=h)
    return call("POST", path, expect, h, json={"version": cur["version"], **(body or {})})


def invitation_token(email: str, tries: int = 20) -> str:
    for _ in range(tries):
        found = httpx.get(f"{MAILPIT}/api/v1/search", params={"query": f"to:{email}"}).json()
        for m in found.get("messages", []):
            body = httpx.get(f"{MAILPIT}/api/v1/message/{m['ID']}").json().get("Text", "")
            hit = re.search(r"/entretien/confirmer/(\S+)", body)
            if hit:
                return hit.group(1)
        time.sleep(0.5)
    raise Failed(f"no invitation e-mail for {email} in Mailpit")


def move_to_past(interview_public_id: str, hours_ago: float) -> None:
    with psycopg.connect(DB_URL) as conn:
        conn.execute(
            "UPDATE interviews SET starts_at = now() - make_interval(secs => %s), "
            "ends_at = now() - make_interval(secs => %s) + interval '1 hour' "
            "WHERE public_id = %s",
            (hours_ago * 3600, hours_ago * 3600, interview_public_id),
        )


def next_workday(after_days: int = 2):
    d = datetime.now(business_tz()).date() + timedelta(days=after_days)
    while d.weekday() not in WORKING_DAYS:
        d += timedelta(days=1)
    return d


def at(day, h: int) -> str:
    return datetime(day.year, day.month, day.day, h, tzinfo=business_tz()).isoformat()


def journey() -> None:
    step("platform is up")
    call("GET", "/health")
    call("GET", "/auth/me", 401)
    if not (HR_EMAIL and HR_PASSWORD):
        raise Failed("HR credentials missing (E2E_HR_EMAIL / FIRST_HR_EMAIL in backend/.env)")
    hr = bearer(call("POST", "/auth/login", json={"email": HR_EMAIL, "password": HR_PASSWORD}))

    step("HR creates the team (6 spaces)")
    ids, h = {}, {"hr": hr}
    for key, name, role in (
        ("manager", "Karim Manager", "manager"),
        ("recruiter", "Rania Recruteur", "recruiter"),
        ("evaluator", "Ines Evaluatrice", "internal_evaluator"),
        ("amel", "Amel Assesseure", "assessor"),
        ("brahim", "Brahim Assesseur", "assessor"),
    ):
        ids[key], h[key] = new_user(hr, key, name, role)
    mh, rh, eh = h["manager"], h["recruiter"], h["evaluator"]

    step("stage 1-2: manager expresses the need, HR approves")
    req = call("POST", "/requests", 201, mh, json={"title": f"Data analyst e2e {RUN}"})
    rid = req["id"]
    req = call(
        "PATCH",
        f"/requests/{rid}",
        200,
        mh,
        json={"version": req["version"], **full_request(title=f"Data analyst e2e {RUN}")},
    )
    versioned(f"/requests/{rid}/submit", mh)
    versioned(f"/requests/{rid}/review/approve", hr, get=f"/requests/{rid}")
    for key, role in (("recruiter", "recruiter"), ("evaluator", "internal_evaluator")):
        call(
            "POST",
            "/assignments",
            201,
            hr,
            json={"user_id": ids[key], "request_id": rid, "role_in_request": role},
        )
    call("PUT", f"/requests/{rid}/grid", 200, mh, json=GRID)

    step("stage 3: posting written by the recruiter, approved by HR")
    post = call("POST", f"/requests/{rid}/posting", 201, rh)
    call(
        "PATCH",
        f"/requests/{rid}/posting",
        200,
        rh,
        json={"version": post["version"], **POSTING_COMPLETE},
    )
    versioned(f"/requests/{rid}/posting/submit", rh)
    post = versioned(f"/requests/{rid}/posting/approve", hr)
    posting_id = post["id"]

    step("stage 4: search strategy approved")
    strat = call("POST", f"/requests/{rid}/strategy", 201, rh)
    call(
        "PATCH",
        f"/requests/{rid}/strategy",
        200,
        rh,
        json={
            "version": strat["version"],
            "channels": [{"name": "LinkedIn", "justification": "Profils data"}],
        },
    )
    versioned(f"/requests/{rid}/strategy/submit", rh)
    versioned(f"/requests/{rid}/strategy/approve", hr)
    assert call("GET", f"/requests/{rid}", headers=mh)["stage"] == 5

    step("stage 5: CVs attached to the offer (public form + recruiter registration)")
    apps = []
    for i in (1, 2):
        email = f"e2e-{RUN}-cand{i}@example.org"
        r = call(
            "POST",
            f"/public/postings/{posting_id}/applications",
            201,
            data={
                "full_name": f"Candidat {i} {RUN}",
                "email": email,
                "consent": "true",
                "document_types": ["cover_letter"],
            },
            files=[
                (
                    "cv",
                    (
                        f"cv{i}.pdf",
                        pdf(
                            f"Candidat {i}\nCréation de tableaux de bord Power BI pour la banque.",
                            "Projets\nProjet universitaire : analyse de ventes en SQL.",
                        ),
                        "application/pdf",
                    ),
                ),
                ("documents", (f"lettre{i}.pdf", pdf("Lettre de motivation"), "application/pdf")),
            ],
        )
        apps.append((r["reference"], email))
    third = call(
        "POST",
        f"/requests/{rid}/applications",
        201,
        rh,
        json={
            "full_name": f"Lina {RUN}",
            "email": f"e2e-{RUN}-lina@example.org",
            "channel": "Salon",
        },
    )["id"]
    detail = call("GET", f"/applications/{apps[0][0]}", headers=rh)
    cv = next(d for d in detail["documents"] if d["doc_type"] == "cv")
    got = http.get(f"/applications/{apps[0][0]}/documents/{cv['id']}/content", headers=rh)
    if got.status_code != 200 or not got.content.startswith(b"%PDF"):
        raise Failed(f"CV download -> {got.status_code}")

    if SERVICE_KEY:
        step("stage 5: CV profile imported by the extraction service")
        payload = json.loads(
            (BACKEND / "app" / "contracts" / "cv_import_request.example.json").read_text("utf-8")
        )
        payload.update(
            application_id=apps[0][0], document_id=cv["id"], document_sha256=cv["sha256"]
        )
        call(
            "POST",
            "/api/internal/candidates/import",
            201,
            {"X-API-Key": SERVICE_KEY, "Idempotency-Key": f"e2e-{RUN}"},
            json=payload,
        )
        found = call("GET", f"/requests/{rid}/applications?skill=SQL", headers=rh)
        assert [i["id"] for i in found["items"]] == [apps[0][0]], found
    else:
        step("stage 5: CV import skipped (set E2E_SERVICE_KEY and INTERNAL_API_KEYS to run it)")
        call("POST", "/api/internal/candidates/import", 401, json={})

    step("stage 6: preselection with reasons")
    versioned(f"/requests/{rid}/preselection/start", rh, get=f"/requests/{rid}")
    for app_id, action in ((apps[0][0], "shortlist"), (apps[1][0], "shortlist"), (third, "reject")):
        v = call("GET", f"/applications/{app_id}", headers=rh)["version"]
        call(
            "POST",
            f"/applications/{app_id}/{action}",
            200,
            rh,
            json={"version": v, "justification": "Décision motivée e2e"},
        )
    versioned(f"/requests/{rid}/preselection/complete", rh, get=f"/requests/{rid}")

    step("stage 7: skills, availabilities, planning, candidate confirmation (Mailpit)")
    sk = call("POST", "/evaluation/skills", 201, eh, json={"label": f"SQL e2e {RUN}"})["id"]
    day = next_workday(2)
    for who in ("amel", "brahim"):
        call(
            "PUT",
            f"/evaluation/assessors/{ids[who]}/skills",
            200,
            eh,
            json={"skills": [{"skill_id": sk, "level": 4}]},
        )
        call(
            "POST",
            "/assessor/availabilities",
            201,
            h[who],
            json={"starts_at": at(day, 8), "ends_at": at(day, 17)},
        )
    interviews = []
    for (app_id, email), (who, hour) in zip(apps, (("amel", 10), ("brahim", 14)), strict=True):
        iv = call(
            "POST",
            f"/evaluation/applications/{app_id}/interviews",
            201,
            eh,
            json={
                "type": "technical",
                "duration_minutes": 60,
                "location": "Salle Atlas, Alger",
                "starts_at": at(day, hour),
                "assignments": [{"skill_id": sk, "assessor_id": ids[who]}],
            },
        )
        token = invitation_token(email)
        assert call("POST", f"/public/interview-links/{token}/confirm")["status"] == "confirmed"
        interviews.append((iv, who))

    step("stage 7: interviews held, assessors submit their grids")
    for n, (iv, who) in enumerate(interviews):
        move_to_past(iv["id"], hours_ago=2 + n)
        url = f"/assessor/interviews/{iv['id']}/evaluation"
        ev = call(
            "PUT",
            url,
            200,
            h[who],
            json={
                "version": 0,
                "recommendation": "favorable",
                "general_assessment": "Entretien e2e",
                "scores": [{"skill_id": sk, "score": 4 - n, "observation": "Observé en direct"}],
            },
        )
        call("POST", f"{url}/submit", 200, h[who], json={"version": ev["version"]})
    versioned(f"/evaluation/requests/{rid}/complete", eh, get=f"/requests/{rid}")

    step("stage 8: comparison and synthesis forwarded")
    call("GET", f"/requests/{rid}/comparison", headers=rh)
    s = call("POST", f"/requests/{rid}/synthesis", 201, rh)
    s = call(
        "PATCH",
        f"/requests/{rid}/synthesis",
        200,
        rh,
        json={
            "version": s["version"],
            "summary": "Synthèse e2e",
            "recommendations": [{"application_id": apps[0][0]}],
        },
    )
    call("POST", f"/requests/{rid}/synthesis/forward", 200, rh, json={"version": s["version"]})

    step("stage 9: decision proposed by the manager, validated by HR, request closed")
    call(
        "POST",
        f"/requests/{rid}/decision",
        201,
        mh,
        json={
            "kind": "hire",
            "application_ids": [apps[0][0]],
            "justification": "Meilleur profil e2e",
        },
    )
    d = call("GET", f"/requests/{rid}/decision", headers=hr)
    d = call("POST", f"/requests/{rid}/decision/validate", 200, hr, json={"version": d["version"]})
    assert d["status"] == "validated" and d["hr_validated_by"] and d["manager_validated_at"]
    closed = versioned(f"/requests/{rid}/close", hr, get=f"/requests/{rid}")
    assert closed["status"] == "closed", closed

    step("traceability: audit log and tracking")
    tracking = call("GET", f"/requests/{rid}/tracking", headers=mh)
    assert all(s["state"] == "done" for s in tracking["checklist"]), tracking
    trail = call("GET", "/audit-logs?action=request_close&page_size=5", headers=hr)["items"]
    assert any(e["entity_id"] == rid for e in trail), trail
    assert call("GET", "/notifications/unread-count", headers=mh)["unread"] > 0
    print(f"request {rid} went through the nine stages")


def main() -> int:
    print(f"e2e against {BASE} (run {RUN})")
    try:
        journey()
    except (Failed, AssertionError, httpx.HTTPError, psycopg.Error) as e:
        print(f"FAIL at step '{STEP}': {e}")
        return 1
    print("e2e OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
