from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.dependencies.pagination import Page
from app.models import Role, User


def list_users(
    db: Session, page: Page, role: Role | None, is_active: bool | None
) -> tuple[list[User], int]:
    stmt = select(User)
    if role is not None:
        stmt = stmt.where(User.role == role)
    if is_active is not None:
        stmt = stmt.where(User.is_active == is_active)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(User.full_name, User.id).offset(page.offset).limit(page.page_size)
    )
    return list(rows), total


def get_by_public_id(db: Session, public_id: str) -> User | None:
    return db.scalar(select(User).where(User.public_id == public_id))


def get_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email))
