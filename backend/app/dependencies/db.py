from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.database import new_session
from app.services.hooks import discard_after_commit, run_after_commit


def get_db() -> Iterator[Session]:
    """One session per request: commit on success, rollback on any error.
    Used with scope="function" so the commit happens before the response is sent."""
    session = new_session()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        discard_after_commit(session)
        raise
    else:
        run_after_commit(session)
    finally:
        session.close()


DbSession = Annotated[Session, Depends(get_db, scope="function")]
