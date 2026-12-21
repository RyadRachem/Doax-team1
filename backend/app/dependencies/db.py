from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.database import new_session


def get_db() -> Iterator[Session]:
    """One session per request: commit on success, rollback on any error.
    Used with scope="function" so the commit happens before the response is sent."""
    session = new_session()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


DbSession = Annotated[Session, Depends(get_db, scope="function")]
