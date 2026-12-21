from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import JobPosting, JobPostingVersion, SearchStrategy


def posting_for(db: Session, request_id: int, lock: bool = False) -> JobPosting | None:
    stmt = select(JobPosting).where(JobPosting.request_id == request_id)
    return db.scalar(stmt.with_for_update() if lock else stmt)


def posting_versions(db: Session, posting_id: int) -> list[JobPostingVersion]:
    return list(
        db.scalars(
            select(JobPostingVersion)
            .where(JobPostingVersion.posting_id == posting_id)
            .order_by(JobPostingVersion.version_no)
        )
    )


def strategy_for(db: Session, request_id: int, lock: bool = False) -> SearchStrategy | None:
    stmt = select(SearchStrategy).where(SearchStrategy.request_id == request_id)
    return db.scalar(stmt.with_for_update() if lock else stmt)
