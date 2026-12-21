"""Stages 6, 8 and 9: manager opinions, evaluation synthesis, final decision, complementary
evaluations."""

from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.ids import new_public_id
from app.models.base import Base, TimestampMixin

OPINION_VALUES = ("favorable", "reserved", "unfavorable")
DECISION_KINDS = ("hire", "hire_nobody")
DECISION_STATUSES = ("pending", "validated", "refused", "superseded")


def _in(values: tuple[str, ...]) -> str:
    return "(" + ",".join(f"'{v}'" for v in values) + ")"


class ManagerOpinion(Base):
    """Stage 6: the recruiter asks the manager's opinion on one application."""

    __tablename__ = "manager_opinions"
    __table_args__ = (
        CheckConstraint("status IN ('requested','given')", name="status"),
        CheckConstraint(f"opinion IS NULL OR opinion IN {_in(OPINION_VALUES)}", name="opinion"),
        CheckConstraint(
            "status = 'requested' OR (opinion IS NOT NULL AND given_at IS NOT NULL)", name="given"
        ),
        Index(
            "uq_manager_opinions_open",
            "application_id",
            unique=True,
            postgresql_where=text("status = 'requested'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(40), unique=True, default=lambda: new_public_id("opn")
    )
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id"), index=True)
    manager_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    requested_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    question: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="requested")
    opinion: Mapped[str | None] = mapped_column(String(20))
    comment: Mapped[str | None] = mapped_column(Text)
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    given_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EvaluationSynthesis(TimestampMixin, Base):
    """Stage 8: the recruiter's synthesis of the evaluations, forwarded to HR. One per round: a
    complementary evaluation (stage 9 -> 7) opens a new round."""

    __tablename__ = "evaluation_syntheses"
    __table_args__ = (
        CheckConstraint("status IN ('draft','forwarded')", name="status"),
        UniqueConstraint("request_id", "round", name="uq_evaluation_syntheses_round"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(40), unique=True, default=lambda: new_public_id("syn")
    )
    request_id: Mapped[int] = mapped_column(ForeignKey("recruitment_requests.id"), index=True)
    round: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(10), default="draft")
    summary: Mapped[str | None] = mapped_column(Text)
    # [{"application_id": public id, "note": str | None}] in the recruiter's order of preference
    recommendations: Mapped[list] = mapped_column(JSON, default=list)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    forwarded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    forwarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")


class FinalDecision(TimestampMixin, Base):
    """Stage 9: hire one or more candidates, or hire nobody. Valid only once both HR and the
    manager validated it; the proposer's validation is recorded at once."""

    __tablename__ = "final_decisions"
    __table_args__ = (
        CheckConstraint(f"kind IN {_in(DECISION_KINDS)}", name="kind"),
        CheckConstraint(f"status IN {_in(DECISION_STATUSES)}", name="status"),
        CheckConstraint(
            "status <> 'validated' OR (hr_validated_at IS NOT NULL "
            "AND manager_validated_at IS NOT NULL)",
            name="dual_validation",
        ),
        Index(
            "uq_final_decisions_open",
            "request_id",
            unique=True,
            postgresql_where=text("status IN ('pending','validated')"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(40), unique=True, default=lambda: new_public_id("dec")
    )
    request_id: Mapped[int] = mapped_column(ForeignKey("recruitment_requests.id"), index=True)
    synthesis_id: Mapped[int | None] = mapped_column(ForeignKey("evaluation_syntheses.id"))
    kind: Mapped[str] = mapped_column(String(20))
    application_ids: Mapped[list] = mapped_column(JSON, default=list)  # public ids (hire)
    justification: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), default="pending")
    proposed_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    hr_validated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    hr_validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    manager_validated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    manager_validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    refused_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    refusal_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")


class ComplementaryEvaluation(Base):
    """Stage 9 -> 7: HR or the manager asks for another evaluation of one candidate. Returned
    when the next synthesis round is forwarded."""

    __tablename__ = "complementary_evaluations"
    __table_args__ = (
        CheckConstraint("status IN ('open','returned')", name="status"),
        CheckConstraint(
            "status = 'open' OR (returned_at IS NOT NULL AND synthesis_id IS NOT NULL)",
            name="returned",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(40), unique=True, default=lambda: new_public_id("cev")
    )
    request_id: Mapped[int] = mapped_column(ForeignKey("recruitment_requests.id"), index=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id"), index=True)
    requested_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="open")
    synthesis_id: Mapped[int | None] = mapped_column(ForeignKey("evaluation_syntheses.id"))
    returned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
