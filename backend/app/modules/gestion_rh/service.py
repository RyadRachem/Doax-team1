from sqlalchemy.orm import Session

from app.core.errors import AppError, conflict, not_found
from app.core.security import hash_password, random_token
from app.models import Role, User
from app.modules.gestion_rh import repository as repo
from app.modules.gestion_rh.schemas import UserCreate, UserUpdate
from app.services import audit


def _snapshot(u: User) -> dict:
    return {"role": u.role.value, "is_active": u.is_active, "full_name": u.full_name}


def create_user(db: Session, actor: User, data: UserCreate) -> tuple[User, str]:
    if repo.get_by_email(db, data.email):
        raise conflict("email_taken", "A user with this email already exists")
    temp = data.temporary_password or random_token(12)
    user = User(
        full_name=data.full_name.strip(),
        email=data.email,
        password_hash=hash_password(temp),
        role=data.role,
        must_change_password=True,
    )
    db.add(user)
    db.flush()
    audit.record(
        db,
        actor_id=actor.id,
        action="user_created",
        entity_type="user",
        entity_id=user.public_id,
        after=_snapshot(user),
    )
    return user, temp


def get_user(db: Session, public_id: str) -> User:
    user = repo.get_by_public_id(db, public_id)
    if user is None:
        raise not_found("User not found")
    return user


def update_user(db: Session, actor: User, public_id: str, data: UserUpdate) -> User:
    user = get_user(db, public_id)
    if data.version != user.version:
        raise conflict("stale_version", "The user was modified by someone else")
    if user.id == actor.id and (data.is_active is False or (data.role and data.role != Role.HR)):
        raise AppError(409, "self_lockout", "You cannot disable or demote yourself")
    before = _snapshot(user)
    if data.full_name is not None:
        user.full_name = data.full_name.strip()
    if data.role is not None:
        user.role = data.role
    if data.is_active is not None:
        user.is_active = data.is_active
    user.version += 1
    db.flush()
    audit.record(
        db,
        actor_id=actor.id,
        action="user_updated",
        entity_type="user",
        entity_id=user.public_id,
        before=before,
        after=_snapshot(user),
    )
    return user
