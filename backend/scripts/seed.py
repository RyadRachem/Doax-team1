"""Creates the first HR account (password from env) and, outside prod, one demo user per role."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.database import new_session  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.models import Role, User  # noqa: E402

DEMO = [
    ("Demo Manager", "manager@doxa.local", Role.MANAGER),
    ("Demo Recruiter", "recruiter@doxa.local", Role.RECRUITER),
    ("Demo Internal Evaluator", "evaluator@doxa.local", Role.INTERNAL_EVALUATOR),
    ("Demo Assessor", "assessor@doxa.local", Role.ASSESSOR),
]


def ensure(db, name: str, email: str, role: Role, password: str) -> bool:
    if db.scalar(select(User).where(User.email == email)):
        return False
    db.add(
        User(
            full_name=name,
            email=email,
            role=role,
            password_hash=hash_password(password),
            must_change_password=False,
        )
    )
    return True


def main() -> None:
    s = get_settings()
    db = new_session()
    try:
        created = [ensure(db, "First HR", s.first_hr_email.lower(), Role.HR, s.first_hr_password)]
        if s.app_env != "prod" and s.seed_demo_password:
            created += [ensure(db, n, e, r, s.seed_demo_password) for n, e, r in DEMO]
        db.commit()
        print(f"seed done: {sum(created)} user(s) created, {len(created) - sum(created)} existed")
    finally:
        db.close()


if __name__ == "__main__":
    main()
