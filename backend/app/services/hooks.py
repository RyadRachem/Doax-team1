import logging
from collections.abc import Callable

from sqlalchemy.orm import Session

logger = logging.getLogger("doxa.hooks")

_KEY = "after_commit"


def after_commit(db: Session, fn: Callable[[], None]) -> None:
    """Queue work (emails, the I1 hook) that must run only once the transaction is committed."""
    db.info.setdefault(_KEY, []).append(fn)


def run_after_commit(db: Session) -> None:
    for fn in db.info.pop(_KEY, []):
        try:
            fn()
        except Exception:  # a failing side effect never rolls back business data
            logger.exception("after-commit callback failed")


def discard_after_commit(db: Session) -> None:
    db.info.pop(_KEY, None)
