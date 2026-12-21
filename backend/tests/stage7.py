"""Shared world for stage 7 API tests: an approved request with its posting, an internal evaluator
assigned to it, four assessors with skills and availability, three shortlisted applications."""

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import update

from app.core.database import new_session
from app.core.security import utcnow
from app.models import (
    Application,
    Assignment,
    Availability,
    Candidate,
    Interview,
    JobPosting,
    RecruitmentRequest,
    Role,
    Skill,
    User,
    UserSkill,
)
from app.services.scheduling import WORKING_DAYS

TZ = ZoneInfo("Africa/Algiers")


def next_workday(after_days: int = 2, weekday: int | None = None) -> date:
    d = datetime.now(TZ).date() + timedelta(days=after_days)
    while d.weekday() not in WORKING_DAYS or (weekday is not None and d.weekday() != weekday):
        d += timedelta(days=1)
    return d


def at(day: date, h: int, m: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, h, m, tzinfo=TZ)


@dataclass
class World:
    evaluator: User
    assessors: dict[str, User]
    skills: dict[str, Skill]
    apps: list[Application]
    candidates: list[Candidate]
    day: date
    day2: date
    h: dict[str, dict] = field(default_factory=dict)  # auth headers by name

    def sid(self, name: str) -> str:
        return self.skills[name].public_id

    def uid(self, name: str) -> str:
        return self.assessors[name].public_id

    def plan_body(self, start: datetime, pairs, minutes: int = 60, type_: str = "technical"):
        return {
            "type": type_,
            "duration_minutes": minutes,
            "location": "Salle Atlas, Alger",
            "starts_at": start.isoformat(),
            "assignments": [
                {"skill_id": self.sid(s), "assessor_id": self.uid(a)} for s, a in pairs
            ],
        }


@pytest.fixture
def w(make_user, auth) -> World:
    evaluator = make_user(Role.INTERNAL_EVALUATOR)
    manager = make_user(Role.MANAGER)
    names = ["amel", "brahim", "chafia", "djamel"]
    assessors = {n: make_user(Role.ASSESSOR) for n in names}
    day = next_workday(2)
    day2 = day + timedelta(days=1)
    while day2.weekday() not in WORKING_DAYS:
        day2 += timedelta(days=1)
    db = new_session()
    try:
        for n, u in assessors.items():
            db.execute(update(User).where(User.id == u.id).values(full_name=n.capitalize()))
            u.full_name = n.capitalize()
        skills = {
            k: Skill(label=label)
            for k, label in {
                "archi": "Architecture logicielle",
                "bdd": "Bases de données",
                "bi": "Power BI",
                "com": "Communication",
            }.items()
        }
        db.add_all(skills.values())
        db.flush()
        levels = {
            "amel": {"archi": 5, "com": 2},
            "brahim": {"archi": 3, "bdd": 4},
            "chafia": {"bdd": 5},
            "djamel": {"bi": 4, "com": 3, "archi": 3},
        }
        for n, sk in levels.items():
            for k, lvl in sk.items():
                db.add(UserSkill(user_id=assessors[n].id, skill_id=skills[k].id, level=lvl))
            for d in (day, day2):
                db.add(Availability(user_id=assessors[n].id, starts_at=at(d, 8), ends_at=at(d, 17)))
        req = RecruitmentRequest(
            manager_id=manager.id, title="Ingénieur logiciel", status="approved"
        )
        db.add(req)
        db.flush()
        posting = JobPosting(
            request_id=req.id,
            title="Ingénieur logiciel",
            status="approved",
            qualifications="Master informatique",
            required_documents=["cv"],
        )
        db.add(posting)
        db.add(
            Assignment(
                user_id=evaluator.id,
                request_id=req.id,
                role_in_request="internal_evaluator",
                starts_at=utcnow() - timedelta(hours=1),
            )
        )
        db.flush()
        candidates, apps = [], []
        for i in range(3):
            c = Candidate(full_name=f"Candidat {i + 1}", email=f"candidat{i + 1}@example.org")
            db.add(c)
            db.flush()
            a = Application(candidate_id=c.id, posting_id=posting.id, status="shortlisted")
            db.add(a)
            candidates.append(c)
            apps.append(a)
        db.commit()
        for obj in [*skills.values(), *candidates, *apps]:
            db.refresh(obj)
        db.expunge_all()
    finally:
        db.close()
    world = World(evaluator, assessors, skills, apps, candidates, day, day2)
    world.h["ie"] = auth(evaluator)
    for n, u in assessors.items():
        world.h[n] = auth(u)
    world.h["manager"] = auth(manager)
    return world


def plan(client, w: World, app_idx: int, start: datetime, pairs, **kw):
    return client.post(
        f"/evaluation/applications/{w.apps[app_idx].public_id}/interviews",
        json=w.plan_body(start, pairs, **kw),
        headers=w.h["ie"],
    )


def planned(client, w: World, app_idx: int, start: datetime, pairs, **kw) -> dict:
    r = plan(client, w, app_idx, start, pairs, **kw)
    assert r.status_code == 201, r.text
    return r.json()


def move_to_past(interview_id: str, hours_ago: float = 2) -> None:
    """Test helper: pretend the interview already took place (shifts its slot only)."""
    db = new_session()
    try:
        start = utcnow() - timedelta(hours=hours_ago)
        db.execute(
            update(Interview)
            .where(Interview.public_id == interview_id)
            .values(starts_at=start, ends_at=start + timedelta(hours=1))
        )
        db.commit()
    finally:
        db.close()


def token_from(mail_body: str) -> str:
    return re.search(r"/entretien/confirmer/(\S+)", mail_body).group(1)


def replan_body(w: World, changes: list[dict], client=None) -> dict:
    """Body of POST /evaluation/replanning/apply."""
    return {"changes": changes}
