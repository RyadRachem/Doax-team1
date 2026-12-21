"""Retry a unit of work once when the database reports a deadlock.

Locks are always taken in the same order (users by ascending id, then the application, then the
candidate), so a deadlock should not happen; if one does, the work is replayed once from a clean
transaction, then the request gets a 409.
"""

from collections.abc import Callable

from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.errors import conflict
from app.services.hooks import discard_after_commit

# PostgreSQL: deadlock_detected, serialization_failure (MySQL equivalent: error 1213).
RETRYABLE_SQLSTATES = frozenset({"40P01", "40001"})


def is_deadlock(exc: BaseException) -> bool:
    orig = getattr(exc, "orig", None)
    return isinstance(exc, DBAPIError) and getattr(orig, "sqlstate", None) in RETRYABLE_SQLSTATES


def retry_on_deadlock[T](db: Session, work: Callable[[], T]) -> T:
    try:
        return work()
    except DBAPIError as exc:
        if not is_deadlock(exc):
            raise
        db.rollback()
        discard_after_commit(db)
    try:
        return work()
    except DBAPIError as exc:
        if not is_deadlock(exc):
            raise
        db.rollback()
        discard_after_commit(db)
        raise conflict(
            "concurrent_update", "Another change was made at the same time, please retry"
        ) from exc
