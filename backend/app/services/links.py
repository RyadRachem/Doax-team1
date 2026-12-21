"""Candidate response links, signed with HMAC-SHA256 (format shared with the agent team).

token   = base64url(payload, no padding) + "." + hex(HMAC-SHA256(secret, base64url part))
payload = {"iid": interview id, "aid": application id, "exp": unix seconds,
           "purpose": "confirm" | "request", "version": interview.link_version}

A link is limited to one interview and one purpose, expires at the earlier of LINK_TTL_DAYS or
the interview start, and dies when the interview changes (link_version goes up on reschedule,
assessor replacement, cancellation or any candidate-facing change). Opening a link (GET) never
changes anything; only the POST of the candidate's button does.
"""

import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import utcnow
from app.models import Application, Interview

PURPOSES = ("confirm", "request")


def _secret() -> bytes:
    return get_settings().link_signing_secret.encode("utf-8")


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def sign(payload: dict) -> str:
    encoded = _b64(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    signature = hmac.new(_secret(), encoded.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{encoded}.{signature}"


def expiry(iv: Interview, now: datetime | None = None) -> datetime:
    now = now or utcnow()
    return min(now + timedelta(days=get_settings().link_ttl_days), iv.starts_at)


def token_for(iv: Interview, application_public_id: str, purpose: str) -> str:
    assert purpose in PURPOSES
    return sign(
        {
            "iid": iv.public_id,
            "aid": application_public_id,
            "exp": int(expiry(iv).timestamp()),
            "purpose": purpose,
            "version": iv.link_version,
        }
    )


def urls(iv: Interview, application_public_id: str) -> dict[str, str]:
    base = get_settings().public_app_url.rstrip("/")
    confirm = token_for(iv, application_public_id, "confirm")
    request = token_for(iv, application_public_id, "request")
    return {
        "confirm_url": f"{base}/entretien/confirmer/{confirm}",
        "reschedule_url": f"{base}/entretien/reporter/{request}",
    }


def bump(iv: Interview) -> None:
    """The interview changed for the candidate: every link sent before stops working."""
    iv.link_version = (iv.link_version or 1) + 1


# ---- validation ----


def _invalid() -> AppError:
    return AppError(404, "invalid_link", "This link is not valid")


def _gone(code: str, message: str) -> AppError:
    return AppError(410, code, message)


def verify(token: str) -> dict:
    """Signature (constant-time) and shape. Raises 404 invalid_link for anything tampered."""
    encoded, sep, signature = token.partition(".")
    if not sep or not encoded or len(signature) != 64:
        raise _invalid()
    expected = hmac.new(_secret(), encoded.encode("ascii", "replace"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature.lower()):
        raise _invalid()
    try:
        payload = json.loads(_unb64(encoded))
    except ValueError as exc:
        raise _invalid() from exc
    if (
        not isinstance(payload, dict)
        or payload.get("purpose") not in PURPOSES
        or not isinstance(payload.get("exp"), int)
        or not isinstance(payload.get("version"), int)
        or not isinstance(payload.get("iid"), str)
        or not isinstance(payload.get("aid"), str)
    ):
        raise _invalid()
    return payload


def resolve(
    db: Session, token: str, purpose: str, lock: bool = False
) -> tuple[Interview, Application]:
    """The interview a link is for. 404 tampered or wrong purpose, 410 expired or outdated."""
    payload = verify(token)
    if payload["purpose"] != purpose:
        raise _invalid()
    if payload["exp"] <= int(utcnow().timestamp()):
        raise _gone("link_expired", "This link has expired")
    stmt = (
        select(Interview, Application)
        .join(Application, Application.id == Interview.application_id)
        .where(Interview.public_id == payload["iid"], Application.public_id == payload["aid"])
    )
    if lock:
        stmt = stmt.with_for_update(of=Interview)
    row = db.execute(stmt).first()
    if row is None:
        raise _invalid()
    iv, app = row
    if payload["version"] != iv.link_version or iv.status == "cancelled":
        raise _gone(
            "link_outdated", "This interview has changed: use the link of the latest e-mail"
        )
    return iv, app
