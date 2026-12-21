"""Demo data for stage 7 (dev only, idempotent). Run after scripts/seed.py.

- internal evaluator: evaluator@doxa.local, assigned to the demo request
- 4 assessors: assessor@, assessor2@, assessor3@, assessor4@doxa.local (password SEED_DEMO_PASSWORD)
  with different skills and availabilities over the next two weeks (Tuesday afternoons included)
- 5 shortlisted applications on "Ingénieur logiciel (démo)"
- 1 interview that already took place (yesterday or the last working day), with a CV, so an
  assessor can fill and submit an evaluation right away

Usage (from backend/):  python scripts/seed_evaluation_demo.py
"""

import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.database import new_session  # noqa: E402
from app.core.security import hash_password, utcnow  # noqa: E402
from app.models import (  # noqa: E402
    Application,
    Assignment,
    Availability,
    Candidate,
    CandidateDocument,
    CvProfile,
    Interview,
    InterviewAssignment,
    JobPosting,
    RecruitmentRequest,
    RequestSkill,
    Role,
    Skill,
    User,
    UserSkill,
)
from app.services.cv_profile import build_profile  # noqa: E402
from app.services.scheduling import WORKING_DAYS, business_tz, overlaps  # noqa: E402
from scripts.demo_files import attach_pdf, example  # noqa: E402

SKILLS = ["Architecture logicielle", "Bases de données", "Power BI", "Communication"]
TUESDAY = 1

# email, name, {skill: level}, availability rule
ASSESSORS = [
    (
        "assessor@doxa.local",
        "Demo Assessor",
        {"Architecture logicielle": 5, "Communication": 3},
        "full",
    ),
    (
        "assessor2@doxa.local",
        "Brahim Saïdi",
        {"Architecture logicielle": 3, "Bases de données": 4},
        "mornings+tuesday",
    ),
    ("assessor3@doxa.local", "Chafia Mansouri", {"Bases de données": 5, "Power BI": 3}, "full"),
    (
        "assessor4@doxa.local",
        "Djamel Haddad",
        {"Power BI": 5, "Communication": 4, "Architecture logicielle": 2},
        "afternoons",
    ),
]
CANDIDATES = ["Yasmine Belkacem", "Karim Ouali", "Lina Cherif", "Sofiane Rahmani", "Nadia Ferhat"]
DOCS_EXAMPLE = example("request")


def get_or_create(db, model, where, **fields):
    row = db.scalar(select(model).filter_by(**where))
    if row is None:
        row = model(**where, **fields)
        db.add(row)
        db.flush()
    return row


def windows(rule: str, day: date) -> list[tuple[int, int]]:
    # Hours as (start, end) in minutes past midnight; working hours are 08:30-16:30.
    if rule == "full":
        return [(510, 990)]
    if rule == "mornings+tuesday":
        return [(510, 990)] if day.weekday() == TUESDAY else [(510, 720)]
    if rule == "afternoons":
        return [(780, 990)]
    raise ValueError(rule)


def working_days(start: date, n: int) -> list[date]:
    out, d = [], start
    while len(out) < n:
        if d.weekday() in WORKING_DAYS:
            out.append(d)
        d += timedelta(days=1)
    return out


def last_working_day(before: date) -> date:
    d = before - timedelta(days=1)
    while d.weekday() not in WORKING_DAYS:
        d -= timedelta(days=1)
    return d


def main() -> None:
    s = get_settings()
    if s.app_env == "prod" or not s.seed_demo_password:
        sys.exit("dev only, and SEED_DEMO_PASSWORD must be set")
    tz = business_tz()
    today = datetime.now(tz).date()
    db = new_session()
    try:
        evaluator = db.scalar(select(User).where(User.email == "evaluator@doxa.local"))
        manager = db.scalar(select(User).where(User.email == "manager@doxa.local"))
        if evaluator is None or manager is None:
            sys.exit("run scripts/seed.py first")

        skills = {label: get_or_create(db, Skill, {"label": label}) for label in SKILLS}

        assessors = {}
        for email, name, levels, rule in ASSESSORS:
            u = db.scalar(select(User).where(User.email == email))
            if u is None:
                u = User(
                    full_name=name,
                    email=email,
                    role=Role.ASSESSOR,
                    password_hash=hash_password(s.seed_demo_password),
                    must_change_password=False,
                )
                db.add(u)
                db.flush()
            assessors[email] = u
            for label, level in levels.items():
                us = get_or_create(
                    db, UserSkill, {"user_id": u.id, "skill_id": skills[label].id}, level=level
                )
                us.level = level
            existing = [
                (a.starts_at, a.ends_at)
                for a in db.scalars(select(Availability).where(Availability.user_id == u.id))
            ]
            for day in [last_working_day(today), *working_days(today, 10)]:
                for h1, h2 in windows(rule, day):
                    base = datetime(day.year, day.month, day.day, tzinfo=tz)
                    st, en = base + timedelta(minutes=h1), base + timedelta(minutes=h2)
                    if not any(overlaps(st, en, a, b) for a, b in existing):
                        db.add(Availability(user_id=u.id, starts_at=st, ends_at=en))
                        existing.append((st, en))

        req = get_or_create(
            db,
            RecruitmentRequest,
            {"public_id": "req_demo_eval"},
            manager_id=manager.id,
            title="Ingénieur logiciel (démo)",
            status="approved",
            stage=7,
            responsibilities="Concevoir et faire évoluer la plateforme de recrutement.",
            languages=["français", "anglais"],
            tools=["PostgreSQL", "Python"],
        )
        for name, cat in (
            ("Architecture logicielle", "must"),
            ("Bases de données", "must"),
            ("Communication", "nice"),
        ):
            get_or_create(
                db,
                RequestSkill,
                {"request_id": req.id, "name_norm": name.lower()},
                name=name,
                category=cat,
            )
        posting = get_or_create(
            db,
            JobPosting,
            {"public_id": "job_demo_eval"},
            request_id=req.id,
            title=req.title,
            status="approved",
            responsibilities=req.responsibilities,
            work_location="Alger",
            qualifications="Master en informatique, 3 ans d'expérience en développement.",
            required_documents=["cv"],
        )
        if not db.scalar(
            select(Assignment).where(
                Assignment.user_id == evaluator.id, Assignment.request_id == req.id
            )
        ):
            db.add(
                Assignment(
                    user_id=evaluator.id,
                    request_id=req.id,
                    role_in_request="internal_evaluator",
                    starts_at=utcnow() - timedelta(days=1),
                )
            )

        apps = []
        for i, name in enumerate(CANDIDATES, 1):
            first = name.split()[0].lower()
            cand = get_or_create(
                db,
                Candidate,
                {"public_id": f"cand_demo_eval_{i}"},
                full_name=name,
                email=f"{first}.demo@example.org",
                city="Alger",
            )
            apps.append(
                get_or_create(
                    db,
                    Application,
                    {"public_id": f"app_demo_eval_{i}"},
                    candidate_id=cand.id,
                    posting_id=posting.id,
                    status="shortlisted",
                )
            )

        # Interview already held (last working day, 10:00-11:00) on the 5th application, with a CV.
        held_app = apps[4]
        doc = get_or_create(
            db,
            CandidateDocument,
            {"public_id": "doc_demo_eval_5"},
            application_id=held_app.id,
            doc_type="cv",
            sha256="e" * 64,
            original_filename="cv_nadia_ferhat.pdf",
            content_type="application/pdf",
        )
        attach_pdf(
            db,
            doc,
            "Nadia Ferhat - Alger\nCréation de tableaux de bord Power BI pour la banque.",
            "Projets\nProjet universitaire : analyse de ventes en SQL.",
        )
        if not db.scalar(select(CvProfile).where(CvProfile.document_id == doc.id)):
            payload = json.loads(DOCS_EXAMPLE.read_text("utf-8"))
            payload["document_sha256"] = doc.sha256
            payload["profile"]["contact"] = None
            db.add(build_profile(payload, held_app.id, doc))
        if not db.scalar(select(Interview).where(Interview.public_id == "int_demo_eval_held")):
            day = last_working_day(today)
            st = datetime(day.year, day.month, day.day, 10, tzinfo=tz)
            iv = Interview(
                public_id="int_demo_eval_held",
                application_id=held_app.id,
                type="technical",
                status="confirmed",
                starts_at=st,
                ends_at=st + timedelta(hours=1),
                duration_minutes=60,
                location="Salle Atlas, siège Doxa",
                planned_by=evaluator.id,
                confirmed_at=st - timedelta(days=2),
            )
            db.add(iv)
            db.flush()
            for email, label in (
                ("assessor@doxa.local", "Architecture logicielle"),
                ("assessor3@doxa.local", "Bases de données"),
            ):
                db.add(
                    InterviewAssignment(
                        interview_id=iv.id,
                        skill_id=skills[label].id,
                        assessor_id=assessors[email].id,
                        status="active",
                        response="accepted",
                        responded_at=st - timedelta(days=3),
                        created_by=evaluator.id,
                    )
                )
        # Assessors reach interviews through a request assignment (R8).
        for email in ("assessor@doxa.local", "assessor3@doxa.local"):
            uid = assessors[email].id
            if not db.scalar(
                select(Assignment).where(
                    Assignment.user_id == uid,
                    Assignment.request_id == req.id,
                    Assignment.role_in_request == "assessor",
                )
            ):
                db.add(
                    Assignment(
                        user_id=uid,
                        request_id=req.id,
                        role_in_request="assessor",
                        starts_at=utcnow() - timedelta(days=1),
                    )
                )
        db.commit()
        tuesdays = [d for d in working_days(today, 10) if d.weekday() == TUESDAY]
        print("stage 7 demo data ready")
        print(f"  request {req.public_id}, posting {posting.public_id}, 5 shortlisted applications")
        print("  held interview int_demo_eval_held (assessor@ and assessor3@ can evaluate it)")
        if tuesdays:
            print(f"  next Tuesday for the withdrawal demo: {tuesdays[0].isoformat()}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
