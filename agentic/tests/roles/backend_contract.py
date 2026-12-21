"""Optional cross-branch check. Run in a fresh interpreter with backend dependencies."""
import argparse
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import secrets
import sys
from types import SimpleNamespace


def check(root):
    # Both services use 'app'. Import the backend first in this test process only.
    sys.path.insert(0, str(root.resolve()))
    os.environ.update(APP_ENV="test", EMAIL_BACKEND="memory", JWT_SECRET=secrets.token_hex(32),
                      ALLOWED_HOSTS="127.0.0.1,localhost")
    import app
    from app.main import app as api
    from app.core.security import create_access_token
    from app.dependencies.db import get_db
    from app.models import Assignment, JobPosting, RecruitmentRequest, RequestPosition, RequestSkill, Role, User
    from app.models.base import Base
    from fastapi.testclient import TestClient
    import httpx
    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool

    app.__path__.append(str(Path(__file__).resolve().parents[2] / "app"))
    from app.roles.backend import BackendError, RoleBackend
    from app.roles.comparison import compare_roles
    from app.roles.preview import preview_request
    from app.modules.gestion_manager.schemas import RequestCreate
    from app.modules.gestion_manager.service import _apply_fields
    from app.services.workflow.requests import request_missing_items

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    models = (User, RecruitmentRequest, RequestPosition, RequestSkill, JobPosting, Assignment)
    Base.metadata.create_all(engine, tables=[model.__table__ for model in models])

    @event.listens_for(Assignment, "load")
    def sqlite_utc(assignment, context):
        # SQLite drops offsets. PostgreSQL returns aware timestamps for these columns.
        assignment.starts_at = assignment.starts_at.replace(tzinfo=timezone.utc)
        assignment.ends_at = assignment.ends_at.replace(tzinfo=timezone.utc)

    def isolated_db():
        with Session(engine) as session:
            yield session

    api.dependency_overrides[get_db] = isolated_db
    with Session(engine) as session:
        for i in (1, 2):
            session.add(User(id=i, public_id=f"usr_{i}", full_name="Test manager", password_hash="unused",
                             role=Role.MANAGER, email=f"manager{i}@example.invalid", must_change_password=False))
            session.add(RecruitmentRequest(
                id=i, public_id=f"req_{i}", manager_id=i, title="API Engineer", status="approved",
                stage=4, positions=[RequestPosition(id=i, location="Alger", count=2)],
                skills=[RequestSkill(id=i, name="Python", name_norm="python", category="must", years=2)]))
            session.add(JobPosting(id=i, request_id=i, title="Backend Developer", status="approved"))
        session.add(User(id=3, public_id="usr_3", full_name="Test recruiter", password_hash="unused",
                         role=Role.RECRUITER, email="recruiter@example.invalid", must_change_password=False))
        now = datetime.now(timezone.utc)
        for i in (1, 2):
            session.add(Assignment(id=i, user_id=3, request_id=i, role_in_request="recruiter",
                                   starts_at=now - timedelta(days=2),
                                   ends_at=now + timedelta(days=1 if i == 1 else -1)))
        session.commit()

    with TestClient(api, base_url="http://127.0.0.1:8000") as client:
        routes = []

        def forward(req):
            assert req.method == "GET"
            routes.append(req.url.path)
            response = client.get(str(req.url), headers={"Authorization": req.headers["authorization"]})
            return httpx.Response(response.status_code, content=response.content)

        backend = RoleBackend(transport=httpx.MockTransport(forward))
        draft = {"job_title": "Backend Developer", "skills": [{"name": "Python", "category": "must_have"}]}
        proposal = preview_request(dict(draft, location="Alger", headcount=2, reason="new_position",
                                        start_date="2027-03-01", responsibilities=["Build APIs"]))
        unsaved = RecruitmentRequest()
        _apply_fields(unsaved, RequestCreate.model_validate(proposal.payload))
        assert not request_missing_items(unsaved)
        print("Request preview passed the backend create schema and completeness checks.")
        token, _ = create_access_token("usr_1", "manager")
        user = SimpleNamespace(user_id="usr_1", token=token)
        report = compare_roles(draft, user, backend)
        assert report.requests_checked == 1
        match, = report.matches
        assert match.request_id == "req_1" and match.basis == "posting"
        assert match.existing_requirements[0].years == 2
        assert routes == ["/auth/me", "/requests", "/requests/req_1/posting"]
        second, _ = create_access_token("usr_2", "manager")
        own = backend.history(token=second, manager_id="usr_2")
        assert [r.id for r in own.requests] == ["req_2"]
        recruiter, _ = create_access_token("usr_3", "recruiter")
        headers = {"Authorization": f"Bearer {recruiter}"}
        assignments = client.get("/assignments", headers=headers).json()["items"]
        assert {a["request_id"]: a["active"] for a in assignments} == {"req_1": True, "req_2": False}
        visible = client.get("/requests", headers=headers).json()["items"]
        assert [r["id"] for r in visible] == ["req_1"]
        assert client.get("/requests/req_2", headers=headers).status_code == 404
        print("Recruiter scope passed. Only the actively assigned request was visible. Expired request returned 404.")
        for user_id, credential, expected in [("usr_2", token, "forbidden"),
                                              ("usr_1", "invalid", "unauthenticated")]:
            try:
                backend.history(token=credential, manager_id=user_id)
            except BackendError as error:
                assert error.code == expected
            else:
                raise AssertionError("Identity mismatch or invalid token accepted")
        print("Backend contract passed: JWT, owner filtering, request page, posting, identity mismatch, invalid token.")
    engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backend", type=Path, help="Path to the checked-out backend directory")
    check(parser.parse_args().backend)
