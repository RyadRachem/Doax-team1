import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

from app.core.config import get_settings

_hasher = PasswordHash((Argon2Hasher(),))
# Verified against when the user does not exist, so both paths cost the same.
DUMMY_HASH = _hasher.hash("dummy-password-for-timing")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password, password_hash)
    except Exception:
        return False


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def random_token(nbytes: int = 48) -> str:
    return secrets.token_urlsafe(nbytes)


def digests_equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def utcnow() -> datetime:
    return datetime.now(UTC)


def create_access_token(user_public_id: str, role: str) -> tuple[str, int]:
    settings = get_settings()
    now = utcnow()
    expires = now + timedelta(minutes=settings.access_ttl_minutes)
    payload = {
        "sub": user_public_id,
        "role": role,
        "jti": uuid.uuid4().hex,
        "iat": int(now.timestamp()),
        "exp": int(expires.timestamp()),
    }
    return jwt.encode(
        payload, settings.jwt_secret, algorithm="HS256"
    ), settings.access_ttl_minutes * 60


def decode_access_token(token: str) -> dict:
    """Raises jwt.PyJWTError on any problem."""
    return jwt.decode(
        token,
        get_settings().jwt_secret,
        algorithms=["HS256"],
        options={"require": ["exp", "sub", "role", "jti"]},
    )
