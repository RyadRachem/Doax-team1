"""Idempotency keys for operations that change data or send e-mails.

The key row is claimed in the operation's own transaction: if the operation fails, the claim
rolls back with it and a retry runs again; if it commits, a retry gets the stored response and
nothing runs (no second update, no second e-mail). A concurrent retry waits on the row lock.
"""

import hashlib
import json
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import Header
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import IdempotencyKey

KEY_PATTERN = r"^[A-Za-z0-9._:-]{1,100}$"

OptionalKey = Annotated[
    str | None, Header(alias="Idempotency-Key", pattern=KEY_PATTERN, max_length=100)
]


def require_key(key: str | None) -> str:
    if not key:
        raise AppError(
            422,
            "validation_error",
            "Invalid request",
            [{"path": "header.Idempotency-Key", "code": "missing"}],
        )
    return key


def _digest(endpoint: str, payload: Any) -> str:
    raw = json.dumps(
        {"endpoint": endpoint, "payload": payload},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _claim(db: Session, user_id: int, key: str, endpoint: str, digest: str) -> IdempotencyKey:
    for _ in range(2):
        new_id = db.scalar(
            insert(IdempotencyKey)
            .values(user_id=user_id, key=key, endpoint=endpoint, request_sha256=digest)
            .on_conflict_do_nothing(index_elements=["user_id", "key"])
            .returning(IdempotencyKey.id)
        )
        if new_id is not None:
            return db.get(IdempotencyKey, new_id)
        # Taken: wait for the other transaction, then read its result.
        row = db.scalar(
            select(IdempotencyKey)
            .where(IdempotencyKey.user_id == user_id, IdempotencyKey.key == key)
            .with_for_update()
        )
        if row is not None:
            return row
    raise AppError(409, "idempotency_in_progress", "The same operation is already running")


def run(
    db: Session,
    *,
    user_id: int,
    key: str | None,
    endpoint: str,
    payload: Any,
    work: Callable[[], Any],
    status_code: int = 200,
) -> Any:
    """Runs `work` once per (user, key). Without a key it simply runs."""
    if not key:
        return work()
    digest = _digest(endpoint, payload)
    row = _claim(db, user_id, key, endpoint, digest)
    if row.endpoint != endpoint or row.request_sha256 != digest:
        raise AppError(
            422,
            "idempotency_key_reused",
            "This Idempotency-Key was already used for a different request",
        )
    if row.response is not None:
        return row.response["body"]  # replay: nothing runs again
    result = work()
    body = result.model_dump(mode="json") if isinstance(result, BaseModel) else result
    if isinstance(body, list):
        body = [b.model_dump(mode="json") if isinstance(b, BaseModel) else b for b in body]
    row.response = {"body": body}
    row.status_code = status_code
    db.flush()
    return result
