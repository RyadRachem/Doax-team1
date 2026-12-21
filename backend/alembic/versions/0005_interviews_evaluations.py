"""stage 7: skills, availabilities, interviews, interview assignments, evaluations

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

NOW = sa.text("now()")
APP_STATUSES_OLD = "('received','screening','shortlisted','rejected','withdrawn','hired')"
APP_STATUSES = "('received','screening','shortlisted','evaluated','rejected','withdrawn','hired')"


def ts(name, **kw):
    return sa.Column(name, sa.DateTime(timezone=True), **kw)


def pk():
    return sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True)


def public_id(table):
    return (
        sa.Column("public_id", sa.String(40), nullable=False),
        sa.UniqueConstraint("public_id", name=f"uq_{table}_public_id"),
    )


def fk(name, target, nullable=False, **kw):
    return sa.Column(name, sa.BigInteger, sa.ForeignKey(target, **kw), nullable=nullable)


def upgrade() -> None:
    op.drop_constraint("ck_applications_status", "applications", type_="check")
    op.create_check_constraint(
        "ck_applications_status", "applications", f"status IN {APP_STATUSES}"
    )

    op.create_table(
        "skills",
        pk(),
        *public_id("skills"),
        sa.Column("label", sa.String(120), nullable=False),
        sa.UniqueConstraint("label", name="uq_skills_label"),
    )
    op.create_table(
        "user_skills",
        pk(),
        fk("user_id", "users.id", ondelete="CASCADE"),
        fk("skill_id", "skills.id"),
        sa.Column("level", sa.Integer, nullable=False),
        sa.UniqueConstraint("user_id", "skill_id", name="uq_user_skills_user_skill"),
        sa.CheckConstraint("level BETWEEN 1 AND 5", name="ck_user_skills_level"),
    )
    op.create_index("ix_user_skills_user_id", "user_skills", ["user_id"])
    op.create_index("ix_user_skills_skill_id", "user_skills", ["skill_id"])

    op.create_table(
        "availabilities",
        pk(),
        *public_id("availabilities"),
        fk("user_id", "users.id", ondelete="CASCADE"),
        ts("starts_at", nullable=False),
        ts("ends_at", nullable=False),
        sa.CheckConstraint("ends_at > starts_at", name="ck_availabilities_period"),
    )
    op.create_index(
        "ix_availabilities_user_period", "availabilities", ["user_id", "starts_at", "ends_at"]
    )

    op.create_table(
        "interviews",
        pk(),
        *public_id("interviews"),
        fk("application_id", "applications.id"),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        ts("starts_at", nullable=False),
        ts("ends_at", nullable=False),
        sa.Column("duration_minutes", sa.Integer, nullable=False),
        sa.Column("location", sa.String(500), nullable=False),
        fk("planned_by", "users.id"),
        sa.Column("confirmation_token_hash", sa.String(64)),
        ts("confirmed_at"),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        ts("created_at", nullable=False, server_default=NOW),
        ts("updated_at", nullable=False, server_default=NOW),
        sa.UniqueConstraint(
            "confirmation_token_hash", name="uq_interviews_confirmation_token_hash"
        ),
        sa.CheckConstraint(
            "status IN ('proposed','confirmed','held','evaluated','to_reschedule','cancelled')",
            name="ck_interviews_status",
        ),
        sa.CheckConstraint(
            "type IN ('hr','technical','situational','manager')", name="ck_interviews_type"
        ),
        sa.CheckConstraint("duration_minutes BETWEEN 15 AND 480", name="ck_interviews_duration"),
        sa.CheckConstraint("ends_at > starts_at", name="ck_interviews_period"),
    )
    op.create_index("ix_interviews_application_id", "interviews", ["application_id"])
    op.create_index("ix_interviews_status_starts", "interviews", ["status", "starts_at"])
    op.create_index("ix_interviews_period", "interviews", ["starts_at", "ends_at"])

    op.create_table(
        "interview_assignments",
        pk(),
        *public_id("interview_assignments"),
        fk("interview_id", "interviews.id"),
        fk("skill_id", "skills.id"),
        fk("assessor_id", "users.id"),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("withdrawal_reason", sa.Text),
        ts("withdrawn_at"),
        fk("created_by", "users.id"),
        ts("created_at", nullable=False, server_default=NOW),
        sa.CheckConstraint(
            "status IN ('active','withdrawn')", name="ck_interview_assignments_status"
        ),
        sa.CheckConstraint(
            "status = 'active' OR (withdrawal_reason IS NOT NULL AND withdrawn_at IS NOT NULL)",
            name="ck_interview_assignments_withdrawal",
        ),
    )
    op.create_index(
        "ix_interview_assignments_interview_id", "interview_assignments", ["interview_id"]
    )
    op.create_index(
        "ix_interview_assignments_assessor_status",
        "interview_assignments",
        ["assessor_id", "status"],
    )
    op.create_index(
        "uq_interview_assignments_active_skill",
        "interview_assignments",
        ["interview_id", "skill_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )

    op.create_table(
        "evaluations",
        pk(),
        *public_id("evaluations"),
        fk("interview_id", "interviews.id"),
        fk("assessor_id", "users.id"),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("general_assessment", sa.Text),
        sa.Column("recommendation", sa.String(20)),
        sa.Column("score", sa.Numeric(3, 2)),
        ts("submitted_at"),
        ts("updated_at", nullable=False, server_default=NOW),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.UniqueConstraint(
            "interview_id", "assessor_id", name="uq_evaluations_interview_assessor"
        ),
        sa.CheckConstraint("status IN ('draft','submitted')", name="ck_evaluations_status"),
        sa.CheckConstraint(
            "recommendation IS NULL OR recommendation IN ('favorable','reserved','unfavorable')",
            name="ck_evaluations_recommendation",
        ),
        sa.CheckConstraint(
            "status = 'draft' OR (submitted_at IS NOT NULL AND score IS NOT NULL)",
            name="ck_evaluations_submitted",
        ),
    )
    op.create_index("ix_evaluations_interview_id", "evaluations", ["interview_id"])
    op.create_index("ix_evaluations_assessor_id", "evaluations", ["assessor_id"])

    op.create_table(
        "evaluation_scores",
        pk(),
        fk("evaluation_id", "evaluations.id", ondelete="CASCADE"),
        fk("skill_id", "skills.id"),
        sa.Column("score", sa.Integer),
        sa.Column("observation", sa.Text),
        sa.UniqueConstraint("evaluation_id", "skill_id", name="uq_evaluation_scores_skill"),
        sa.CheckConstraint(
            "score IS NULL OR score BETWEEN 1 AND 5", name="ck_evaluation_scores_score"
        ),
    )
    op.create_index("ix_evaluation_scores_evaluation_id", "evaluation_scores", ["evaluation_id"])

    # A submitted evaluation (and its notes) can never be changed or deleted.
    op.execute(
        """
        CREATE FUNCTION evaluations_locked() RETURNS trigger AS $$
        BEGIN
            IF OLD.status = 'submitted' THEN
                RAISE EXCEPTION 'submitted evaluations are immutable';
            END IF;
            IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER evaluations_no_change_after_submit
        BEFORE UPDATE OR DELETE ON evaluations
        FOR EACH ROW EXECUTE FUNCTION evaluations_locked()
        """
    )
    op.execute(
        """
        CREATE FUNCTION evaluation_scores_locked() RETURNS trigger AS $$
        DECLARE s varchar;
        BEGIN
            SELECT status INTO s FROM evaluations
            WHERE id = COALESCE(NEW.evaluation_id, OLD.evaluation_id);
            IF s = 'submitted' THEN
                RAISE EXCEPTION 'submitted evaluations are immutable';
            END IF;
            IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER evaluation_scores_no_change_after_submit
        BEFORE INSERT OR UPDATE OR DELETE ON evaluation_scores
        FOR EACH ROW EXECUTE FUNCTION evaluation_scores_locked()
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS evaluation_scores_no_change_after_submit ON evaluation_scores"
    )
    op.execute("DROP FUNCTION IF EXISTS evaluation_scores_locked()")
    op.execute("DROP TRIGGER IF EXISTS evaluations_no_change_after_submit ON evaluations")
    op.execute("DROP FUNCTION IF EXISTS evaluations_locked()")
    for t in (
        "evaluation_scores",
        "evaluations",
        "interview_assignments",
        "interviews",
        "availabilities",
        "user_skills",
        "skills",
    ):
        op.drop_table(t)
    op.drop_constraint("ck_applications_status", "applications", type_="check")
    op.create_check_constraint(
        "ck_applications_status", "applications", f"status IN {APP_STATUSES_OLD}"
    )
