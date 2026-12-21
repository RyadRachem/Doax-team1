from datetime import timedelta

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import independent_session
from app.core.errors import AppError, unauthorized
from app.core.ids import new_public_id
from app.core.security import (
    DUMMY_HASH,
    create_access_token,
    hash_password,
    random_token,
    sha256_hex,
    utcnow,
    verify_password,
)
from app.middleware.rate_limit import check_limit
from app.models import RefreshToken, User
from app.modules.gestion_auth import repository as repo
from app.modules.gestion_auth.schemas import TokenOut
from app.services import audit

INVALID_CREDENTIALS = "Invalid email or password"


def _issue_tokens(db: Session, user: User, family_id: str | None = None) -> TokenOut:
    settings = get_settings()
    raw = random_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            family_id=family_id or new_public_id("fam"),
            token_hash=sha256_hex(raw),
            expires_at=utcnow() + timedelta(days=settings.refresh_ttl_days),
        )
    )
    access, expires_in = create_access_token(user.public_id, user.role.value)
    return TokenOut(
        access_token=access,
        refresh_token=raw,
        expires_in=expires_in,
        must_change_password=user.must_change_password,
    )


def login(db: Session, email: str, password: str) -> TokenOut:
    email = email.strip().lower()
    wait = check_limit(f"login:email:{sha256_hex(email)}", get_settings().rate_login_email)
    if wait:
        raise AppError(429, "rate_limited", "Too many requests", headers={"Retry-After": str(wait)})
    user = repo.get_user_by_email(db, email)
    # Always verify, against a dummy hash if needed, so timing does not reveal which emails exist.
    password_ok = verify_password(password, user.password_hash if user else DUMMY_HASH)
    if user is None or not password_ok or not user.is_active:
        with independent_session() as audit_db:
            audit.record(
                audit_db,
                actor_id=None,
                action="login_failed",
                entity_type="auth",
                after={"email_masked": audit.mask_email(email)},
            )
        raise unauthorized("invalid_credentials", INVALID_CREDENTIALS)
    tokens = _issue_tokens(db, user)
    audit.record(db, actor_id=user.id, action="login", entity_type="user", entity_id=user.public_id)
    return tokens


def refresh(db: Session, raw_token: str) -> TokenOut:
    now = utcnow()
    row = repo.get_refresh_by_hash(db, sha256_hex(raw_token), lock=True)
    if row is None:
        raise unauthorized("invalid_token", "Invalid refresh token")
    if row.rotated_at is not None or row.revoked_at is not None:
        family_id, user_id = row.family_id, row.user_id
        db.rollback()  # release the row lock before the independent transaction touches the family
        with independent_session() as other:
            repo.revoke_family(other, family_id, now)
            audit.record(
                other,
                actor_id=user_id,
                action="refresh_token_reuse",
                entity_type="auth",
                after={"family_revoked": True},
            )
        raise unauthorized("invalid_token", "Invalid refresh token")
    user = db.get(User, row.user_id)
    if row.expires_at <= now or user is None or not user.is_active:
        raise unauthorized("invalid_token", "Invalid refresh token")
    row.rotated_at = now
    return _issue_tokens(db, user, family_id=row.family_id)


def logout(db: Session, user: User, raw_token: str | None) -> None:
    now = utcnow()
    if raw_token:
        row = repo.get_refresh_by_hash(db, sha256_hex(raw_token))
        if row is not None and row.user_id == user.id:
            repo.revoke_family(db, row.family_id, now)
    else:
        repo.revoke_all_for_user(db, user.id, now)
    audit.record(
        db, actor_id=user.id, action="logout", entity_type="user", entity_id=user.public_id
    )


def change_password(db: Session, user: User, current: str, new: str) -> TokenOut:
    settings = get_settings()
    if not verify_password(current, user.password_hash):
        raise AppError(
            422,
            "validation_error",
            "Invalid request",
            [{"path": "body.current_password", "code": "incorrect_password"}],
        )
    problems = []
    if len(new) < settings.password_min_length:
        problems.append({"path": "body.new_password", "code": "password_too_short"})
    if new == current:
        problems.append({"path": "body.new_password", "code": "password_unchanged"})
    if problems:
        raise AppError(422, "validation_error", "Invalid request", problems)
    user.password_hash = hash_password(new)
    user.must_change_password = False
    user.version += 1
    repo.revoke_all_for_user(db, user.id, utcnow())
    audit.record(
        db,
        actor_id=user.id,
        action="password_changed",
        entity_type="user",
        entity_id=user.public_id,
    )
    return _issue_tokens(db, user)
