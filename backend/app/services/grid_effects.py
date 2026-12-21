"""Effects of a new grid version after the lock (R6). Filled in by later phases."""

from sqlalchemy.orm import Session


def after_new_version(db: Session, req, old, new) -> None:
    # Phase 7: mark evaluations with grid_version < new.version_no as flagged_outdated.
    # Phase 8: in-app notification to each assessor concerned.
    return None
