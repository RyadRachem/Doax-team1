"""Stage 7: skills, availability, interviews, per-skill assessor assignments, evaluations."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.ids import new_public_id
from app.models.base import Base, TimestampMixin

INTERVIEW_TYPES = ("hr", "technical", "situational", "manager")
# proposed: waiting for the assessors' answers; invited: every assessor accepted, the candidate
# was invited; confirmed: the candidate confirmed (the "scheduled" state).
INTERVIEW_STATUSES = (
    "proposed",
    "invited",
    "confirmed",
    "held",
    "evaluated",
    "to_reschedule",
    "cancelled",
)
# Statuses in which an interview holds its slot (for assessors and candidate).
BOOKED_STATUSES = ("proposed", "invited", "confirmed", "held", "evaluated", "to_reschedule")
# Assessor answers that hold the assessor's slot (a declined row is also withdrawn).
HOLDING_RESPONSES = ("pending", "accepted")
ASSESSOR_RESPONSES = ("pending", "accepted", "declined")
RECOMMENDATIONS = ("favorable", "reserved", "unfavorable")


def _in(values: tuple[str, ...]) -> str:
    return "(" + ",".join(f"'{v}'" for v in values) + ")"


class Skill(Base):
    """Skill catalogue (competence)."""

    __tablename__ = "skills"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(40), unique=True, default=lambda: new_public_id("skl")
    )
    label: Mapped[str] = mapped_column(String(120), unique=True)


class UserSkill(Base):
    """Skill held by an assessor, level 1-5 (utilisateur_competence)."""

    __tablename__ = "user_skills"
    __table_args__ = (
        UniqueConstraint("user_id", "skill_id", name="uq_user_skills_user_skill"),
        CheckConstraint("level BETWEEN 1 AND 5", name="level"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    skill_id: Mapped[int] = mapped_column(ForeignKey("skills.id"), index=True)
    level: Mapped[int] = mapped_column(Integer)


class Availability(Base):
    """Availability slot of an assessor (disponibilite). No overlap per user, checked under lock."""

    __tablename__ = "availabilities"
    __table_args__ = (
        CheckConstraint("ends_at > starts_at", name="period"),
        Index("ix_availabilities_user_period", "user_id", "starts_at", "ends_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(40), unique=True, default=lambda: new_public_id("avl")
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Unavailability(Base):
    """A period when an assessor cannot take interviews. Part of the calendar view."""

    __tablename__ = "unavailabilities"
    __table_args__ = (
        CheckConstraint("ends_at > starts_at", name="period"),
        Index("ix_unavailabilities_user_period", "user_id", "starts_at", "ends_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(40), unique=True, default=lambda: new_public_id("una")
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Notification(Base):
    """In-app notification for one user."""

    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_user_created", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(40), unique=True, default=lambda: new_public_id("ntf")
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(40))
    entity_type: Mapped[str] = mapped_column(String(30))
    entity_ref: Mapped[str] = mapped_column(String(40))  # public id
    message: Mapped[str] = mapped_column(String(500))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Interview(TimestampMixin, Base):
    """Interview of one application (entretien)."""

    __tablename__ = "interviews"
    __table_args__ = (
        CheckConstraint(f"status IN {_in(INTERVIEW_STATUSES)}", name="status"),
        CheckConstraint(f"type IN {_in(INTERVIEW_TYPES)}", name="type"),
        CheckConstraint("duration_minutes BETWEEN 15 AND 480", name="duration"),
        CheckConstraint("ends_at > starts_at", name="period"),
        Index("ix_interviews_status_starts", "status", "starts_at"),
        Index("ix_interviews_period", "starts_at", "ends_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(40), unique=True, default=lambda: new_public_id("int")
    )
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id"), index=True)
    type: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="proposed")
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    duration_minutes: Mapped[int] = mapped_column(Integer)
    location: Mapped[str] = mapped_column(String(500))  # place or video link
    preparation: Mapped[str | None] = mapped_column(Text)  # instructions for the candidate
    planned_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    # sha256 of the token sent to the candidate; the raw token is never stored.
    confirmation_token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    # Goes up on every candidate-facing change: links signed with an older value are refused.
    link_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")

    assignments: Mapped[list["InterviewAssignment"]] = relationship(
        order_by="InterviewAssignment.id", viewonly=True
    )


class InterviewAssignment(Base):
    """Who assesses which skill in an interview (affectation). Withdrawals are kept as history."""

    __tablename__ = "interview_assignments"
    __table_args__ = (
        CheckConstraint("status IN ('active','withdrawn')", name="status"),
        CheckConstraint(
            "status = 'active' OR (withdrawal_reason IS NOT NULL AND withdrawn_at IS NOT NULL)",
            name="withdrawal",
        ),
        Index(
            "uq_interview_assignments_active_skill",
            "interview_id",
            "skill_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        Index("ix_interview_assignments_assessor_status", "assessor_id", "status"),
        CheckConstraint(f"response IN {_in(ASSESSOR_RESPONSES)}", name="response"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(40), unique=True, default=lambda: new_public_id("iasg")
    )
    interview_id: Mapped[int] = mapped_column(ForeignKey("interviews.id"), index=True)
    skill_id: Mapped[int] = mapped_column(ForeignKey("skills.id"))
    assessor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(20), default="active")
    # The assessor's answer to the proposal (pending until accepted or declined).
    response: Mapped[str] = mapped_column(String(10), default="pending", server_default="pending")
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawal_reason: Mapped[str | None] = mapped_column(Text)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Evaluation(Base):
    """One assessor's report on one interview. A submitted evaluation is immutable (trigger)."""

    __tablename__ = "evaluations"
    __table_args__ = (
        UniqueConstraint("interview_id", "assessor_id", name="uq_evaluations_interview_assessor"),
        CheckConstraint("status IN ('draft','submitted')", name="status"),
        CheckConstraint(
            f"recommendation IS NULL OR recommendation IN {_in(RECOMMENDATIONS)}",
            name="recommendation",
        ),
        CheckConstraint(
            "status = 'draft' OR (submitted_at IS NOT NULL AND score IS NOT NULL)",
            name="submitted",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(40), unique=True, default=lambda: new_public_id("eval")
    )
    interview_id: Mapped[int] = mapped_column(ForeignKey("interviews.id"), index=True)
    assessor_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    general_assessment: Mapped[str | None] = mapped_column(Text)
    recommendation: Mapped[str | None] = mapped_column(String(20))
    score: Mapped[Decimal | None] = mapped_column(Numeric(3, 2))  # mean of the notes
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")

    scores: Mapped[list["EvaluationScore"]] = relationship(
        cascade="all, delete-orphan", order_by="EvaluationScore.id"
    )


class EvaluationScore(Base):
    """Note 1-5 and observation for one skill (evaluation_note)."""

    __tablename__ = "evaluation_scores"
    __table_args__ = (
        UniqueConstraint("evaluation_id", "skill_id", name="uq_evaluation_scores_skill"),
        CheckConstraint("score IS NULL OR score BETWEEN 1 AND 5", name="score"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    evaluation_id: Mapped[int] = mapped_column(
        ForeignKey("evaluations.id", ondelete="CASCADE"), index=True
    )
    skill_id: Mapped[int] = mapped_column(ForeignKey("skills.id"))
    score: Mapped[int | None] = mapped_column(Integer)  # nullable while the draft is incomplete
    observation: Mapped[str | None] = mapped_column(Text)


RESCHEDULE_REQUEST_RESOLUTIONS = ("rescheduled", "kept", "cancelled", "other")


class RescheduleRequest(Base):
    """A candidate's "request another time", sent from a signed link. The interview itself is
    unchanged until the evaluator decides."""

    __tablename__ = "reschedule_requests"
    __table_args__ = (
        CheckConstraint("status IN ('open','resolved')", name="status"),
        CheckConstraint(
            f"resolution IS NULL OR resolution IN {_in(RESCHEDULE_REQUEST_RESOLUTIONS)}",
            name="resolution",
        ),
        CheckConstraint(
            "status = 'open' OR (resolution IS NOT NULL AND resolved_at IS NOT NULL)",
            name="resolved",
        ),
        Index("ix_reschedule_requests_interview_status", "interview_id", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(40), unique=True, default=lambda: new_public_id("rrq")
    )
    interview_id: Mapped[int] = mapped_column(ForeignKey("interviews.id"))
    interview_link_version: Mapped[int] = mapped_column(Integer)
    message: Mapped[str] = mapped_column(Text)
    preferred_slots: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(10), default="open")
    resolution: Mapped[str | None] = mapped_column(String(20))
    resolution_note: Mapped[str | None] = mapped_column(Text)
    resolved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


REMINDER_STATUSES = ("scheduled", "sending", "sent", "failed", "unknown", "cancelled")


class InterviewReminder(Base):
    """Automatic candidate reminder (fixed template). One live reminder per interview and kind;
    a reminder belongs to one interview version and dies when the interview changes."""

    __tablename__ = "interview_reminders"
    __table_args__ = (
        CheckConstraint(f"status IN {_in(REMINDER_STATUSES)}", name="status"),
        Index(
            "uq_interview_reminders_live",
            "interview_id",
            "kind",
            unique=True,
            postgresql_where=text("status IN ('scheduled','sending')"),
        ),
        Index("ix_interview_reminders_status_due", "status", "due_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(40), unique=True, default=lambda: new_public_id("rem")
    )
    interview_id: Mapped[int] = mapped_column(ForeignKey("interviews.id"), index=True)
    kind: Mapped[str] = mapped_column(String(30), default="candidate_24h")
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    interview_link_version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), default="scheduled")
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_reason: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


MESSAGE_KINDS = ("replanning", "clarification", "availability_request")
MESSAGE_STATUSES = ("queued", "sent", "failed", "unknown")


class CandidateMessage(Base):
    """A candidate e-mail whose exact content a human approved (through the agent's pending
    action). The backend sends this content only, after commit; links are substituted at send
    time and never stored."""

    __tablename__ = "candidate_messages"
    __table_args__ = (
        CheckConstraint(f"kind IN {_in(MESSAGE_KINDS)}", name="kind"),
        CheckConstraint(f"status IN {_in(MESSAGE_STATUSES)}", name="status"),
        CheckConstraint("language IN ('fr','en')", name="language"),
        UniqueConstraint("operation_key", "candidate_id", name="uq_candidate_messages_op_cand"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(40), unique=True, default=lambda: new_public_id("msg")
    )
    operation_key: Mapped[str] = mapped_column(String(100), index=True)  # pending action id
    kind: Mapped[str] = mapped_column(String(30))
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id"))
    primary_interview_id: Mapped[int] = mapped_column(ForeignKey("interviews.id"), index=True)
    interview_ids: Mapped[list] = mapped_column(JSON)  # public ids, for link placeholders
    language: Mapped[str] = mapped_column(String(2))
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)  # as approved (placeholders not substituted)
    content_sha256: Mapped[str] = mapped_column(String(64))  # of the whole approved operation
    approved_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ai_assisted: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(10), default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(String(300))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
