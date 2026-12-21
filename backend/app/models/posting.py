from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.ids import new_public_id
from app.models.base import Base, TimestampMixin

DOCUMENT_TYPES = (
    "cv",
    "cover_letter",
    "diploma",
    "transcript",
    "certificate",
    "portfolio",
    "other",
)
REVIEW_STATUSES = "('draft','submitted','approved','returned')"


class JobPosting(TimestampMixin, Base):
    __tablename__ = "job_postings"
    __table_args__ = (CheckConstraint(f"status IN {REVIEW_STATUSES}", name="status"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(40), unique=True, default=lambda: new_public_id("post")
    )
    request_id: Mapped[int] = mapped_column(ForeignKey("recruitment_requests.id"), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    title: Mapped[str | None] = mapped_column(String(200))
    responsibilities: Mapped[str | None] = mapped_column(Text)
    work_location: Mapped[str | None] = mapped_column(String(300))
    qualifications: Mapped[str | None] = mapped_column(Text)
    employment_terms: Mapped[str | None] = mapped_column(Text)
    required_documents: Mapped[list] = mapped_column(JSON, default=list)
    review_comment: Mapped[str | None] = mapped_column(Text)
    submissions: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")


class JobPostingVersion(Base):
    __tablename__ = "job_posting_versions"
    __table_args__ = (
        UniqueConstraint("posting_id", "version_no", name="uq_job_posting_versions_no"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    posting_id: Mapped[int] = mapped_column(ForeignKey("job_postings.id"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict] = mapped_column(JSON)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SearchStrategy(TimestampMixin, Base):
    __tablename__ = "search_strategies"
    __table_args__ = (CheckConstraint(f"status IN {REVIEW_STATUSES}", name="status"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(40), unique=True, default=lambda: new_public_id("strat")
    )
    request_id: Mapped[int] = mapped_column(ForeignKey("recruitment_requests.id"), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    # [{"name", "justification", "done_at"}]
    channels: Mapped[list] = mapped_column(JSON, default=list)
    review_comment: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")


class EvaluationGrid(Base):
    """One grid version in force per recruitment (R6). Locked at the first interview."""

    __tablename__ = "evaluation_grids"
    __table_args__ = (UniqueConstraint("request_id", "version_no", name="uq_evaluation_grids_no"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(40), unique=True, default=lambda: new_public_id("grid")
    )
    request_id: Mapped[int] = mapped_column(ForeignKey("recruitment_requests.id"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    change_reason: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")

    criteria: Mapped[list["GridCriterion"]] = relationship(
        cascade="all, delete-orphan", order_by="GridCriterion.position"
    )


class GridCriterion(Base):
    __tablename__ = "grid_criteria"
    __table_args__ = (
        CheckConstraint("weight > 0 AND weight <= 100", name="weight"),
        CheckConstraint("scale_max BETWEEN 2 AND 20", name="scale_max"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(40), unique=True, default=lambda: new_public_id("crit")
    )
    grid_id: Mapped[int] = mapped_column(
        ForeignKey("evaluation_grids.id", ondelete="CASCADE"), index=True
    )
    skill_id: Mapped[int | None] = mapped_column(ForeignKey("request_skills.id"))
    position: Mapped[int] = mapped_column(Integer)
    label: Mapped[str] = mapped_column(String(200))
    weight: Mapped[int] = mapped_column(Integer)
    scale_max: Mapped[int] = mapped_column(Integer)
    score_meanings: Mapped[dict] = mapped_column(JSON, default=dict)
