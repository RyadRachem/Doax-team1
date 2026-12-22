import enum
from datetime import date, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.ids import new_public_id
from app.models.base import Base, TimestampMixin


class RequestStatus(enum.StrEnum):
    DRAFT = "draft"
    SUBMITTED = "submitted"
    APPROVED = "approved"
    RETURNED = "returned"
    REJECTED = "rejected"
    CLOSED = "closed"


class SkillCategory(enum.StrEnum):
    MUST = "must"
    LEARNABLE = "learnable"
    NICE = "nice"


class RecruitmentRequest(TimestampMixin, Base):
    __tablename__ = "recruitment_requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft','submitted','approved','returned','rejected','closed')",
            name="status",
        ),
        CheckConstraint("stage BETWEEN 1 AND 9", name="stage"),
        CheckConstraint(
            "status <> 'rejected' OR (rejection_code IS NOT NULL AND rejection_text IS NOT NULL)",
            name="rejection_reason",
        ),
        CheckConstraint(
            "closure_kind IS NULL OR closure_kind IN ('completed','cancelled')",
            name="closure_kind",
        ),
        Index("ix_recruitment_requests_manager_status", "manager_id", "status"),
        Index("ix_recruitment_requests_status_stage", "status", "stage"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(40), unique=True, default=lambda: new_public_id("req")
    )
    manager_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str | None] = mapped_column(String(200))
    reason: Mapped[str | None] = mapped_column(String(100))
    reason_details: Mapped[str | None] = mapped_column(Text)
    start_date: Mapped[date | None] = mapped_column(Date, index=True)
    responsibilities: Mapped[str | None] = mapped_column(Text)
    department: Mapped[str | None] = mapped_column(String(200))
    experience: Mapped[str | None] = mapped_column(Text)
    additional_info: Mapped[str | None] = mapped_column(Text)
    languages: Mapped[list] = mapped_column(JSON, default=list)
    tools: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    stage: Mapped[int] = mapped_column(SmallInteger, default=1, server_default="1")
    rejection_code: Mapped[str | None] = mapped_column(String(40))
    rejection_text: Mapped[str | None] = mapped_column(Text)
    submissions: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Set when the request is closed: completed (final decision) or cancelled (with a reason).
    closure_kind: Mapped[str | None] = mapped_column(String(12))
    closed_reason: Mapped[str | None] = mapped_column(Text)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")

    positions: Mapped[list["RequestPosition"]] = relationship(
        cascade="all, delete-orphan", order_by="RequestPosition.id"
    )
    skills: Mapped[list["RequestSkill"]] = relationship(
        cascade="all, delete-orphan", order_by="RequestSkill.id"
    )


class RequestPosition(Base):
    __tablename__ = "request_positions"
    __table_args__ = (CheckConstraint("count IS NULL OR count >= 1", name="count"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    request_id: Mapped[int] = mapped_column(
        ForeignKey("recruitment_requests.id", ondelete="CASCADE"), index=True
    )
    location: Mapped[str | None] = mapped_column(String(200))
    count: Mapped[int | None] = mapped_column(Integer)


class RequestSkill(Base):
    __tablename__ = "request_skills"
    __table_args__ = (
        UniqueConstraint("request_id", "name_norm", name="uq_request_skills_request_name"),
        CheckConstraint("category IN ('must','learnable','nice')", name="category"),
        CheckConstraint("years IS NULL OR years >= 0", name="years"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    request_id: Mapped[int] = mapped_column(
        ForeignKey("recruitment_requests.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    name_norm: Mapped[str] = mapped_column(String(120), index=True)
    category: Mapped[str] = mapped_column(String(10))
    level: Mapped[str | None] = mapped_column(String(40))
    years: Mapped[int | None] = mapped_column(Integer)


class RequestVersion(Base):
    """Snapshot taken at every submission, so earlier versions stay visible after a return."""

    __tablename__ = "request_versions"
    __table_args__ = (UniqueConstraint("request_id", "version_no", name="uq_request_versions_no"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("recruitment_requests.id"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict] = mapped_column(JSON)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RequestComment(Base):
    __tablename__ = "request_comments"
    __table_args__ = (
        Index("ix_request_comments_request_created", "request_id", "created_at"),
        CheckConstraint("kind IN ('comment','return','reject')", name="kind"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(40), unique=True, default=lambda: new_public_id("cmt")
    )
    request_id: Mapped[int] = mapped_column(ForeignKey("recruitment_requests.id"))
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(10), default="comment")
    body: Mapped[str] = mapped_column(Text)
    # Request version (number of submissions) the message refers to; None for older messages.
    submission_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
