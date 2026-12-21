"""recruitment requests, assignments, status history, email log

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

NOW = sa.text("now()")


def ts(name, **kw):
    return sa.Column(name, sa.DateTime(timezone=True), **kw)


def upgrade() -> None:
    op.create_table(
        "recruitment_requests",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(40), nullable=False),
        sa.Column("manager_id", sa.BigInteger, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("title", sa.String(200)),
        sa.Column("reason", sa.String(100)),
        sa.Column("reason_details", sa.Text),
        sa.Column("start_date", sa.Date),
        sa.Column("responsibilities", sa.Text),
        sa.Column("languages", sa.JSON, nullable=False),
        sa.Column("tools", sa.JSON, nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("stage", sa.SmallInteger, nullable=False, server_default="1"),
        sa.Column("rejection_code", sa.String(40)),
        sa.Column("rejection_text", sa.Text),
        sa.Column("submissions", sa.Integer, nullable=False, server_default="0"),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        ts("created_at", nullable=False, server_default=NOW),
        ts("updated_at", nullable=False, server_default=NOW),
        sa.UniqueConstraint("public_id", name="uq_recruitment_requests_public_id"),
        sa.CheckConstraint(
            "status IN ('draft','submitted','approved','returned','rejected','closed')",
            name="ck_recruitment_requests_status",
        ),
        sa.CheckConstraint("stage BETWEEN 1 AND 9", name="ck_recruitment_requests_stage"),
        sa.CheckConstraint(
            "status <> 'rejected' OR (rejection_code IS NOT NULL AND rejection_text IS NOT NULL)",
            name="ck_recruitment_requests_rejection_reason",
        ),
    )
    op.create_index("ix_recruitment_requests_manager_id", "recruitment_requests", ["manager_id"])
    op.create_index("ix_recruitment_requests_start_date", "recruitment_requests", ["start_date"])
    op.create_index(
        "ix_recruitment_requests_manager_status", "recruitment_requests", ["manager_id", "status"]
    )
    op.create_index(
        "ix_recruitment_requests_status_stage", "recruitment_requests", ["status", "stage"]
    )

    op.create_table(
        "request_positions",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column(
            "request_id",
            sa.BigInteger,
            sa.ForeignKey("recruitment_requests.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("location", sa.String(200)),
        sa.Column("count", sa.Integer),
        sa.CheckConstraint("count IS NULL OR count >= 1", name="ck_request_positions_count"),
    )
    op.create_index("ix_request_positions_request_id", "request_positions", ["request_id"])

    op.create_table(
        "request_skills",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column(
            "request_id",
            sa.BigInteger,
            sa.ForeignKey("recruitment_requests.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("name_norm", sa.String(120), nullable=False),
        sa.Column("category", sa.String(10), nullable=False),
        sa.Column("level", sa.String(40)),
        sa.Column("years", sa.Integer),
        sa.UniqueConstraint("request_id", "name_norm", name="uq_request_skills_request_name"),
        sa.CheckConstraint(
            "category IN ('must','learnable','nice')", name="ck_request_skills_category"
        ),
        sa.CheckConstraint("years IS NULL OR years >= 0", name="ck_request_skills_years"),
    )
    op.create_index("ix_request_skills_request_id", "request_skills", ["request_id"])
    op.create_index("ix_request_skills_name_norm", "request_skills", ["name_norm"])

    op.create_table(
        "request_versions",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column(
            "request_id", sa.BigInteger, sa.ForeignKey("recruitment_requests.id"), nullable=False
        ),
        sa.Column("version_no", sa.Integer, nullable=False),
        sa.Column("snapshot", sa.JSON, nullable=False),
        sa.Column("author_id", sa.BigInteger, sa.ForeignKey("users.id"), nullable=False),
        ts("created_at", nullable=False, server_default=NOW),
        sa.UniqueConstraint("request_id", "version_no", name="uq_request_versions_no"),
    )
    op.create_index("ix_request_versions_request_id", "request_versions", ["request_id"])

    op.create_table(
        "request_comments",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(40), nullable=False),
        sa.Column(
            "request_id", sa.BigInteger, sa.ForeignKey("recruitment_requests.id"), nullable=False
        ),
        sa.Column("author_id", sa.BigInteger, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("body", sa.Text, nullable=False),
        ts("created_at", nullable=False, server_default=NOW),
        sa.UniqueConstraint("public_id", name="uq_request_comments_public_id"),
        sa.CheckConstraint(
            "kind IN ('comment','return','reject')", name="ck_request_comments_kind"
        ),
    )
    op.create_index(
        "ix_request_comments_request_created", "request_comments", ["request_id", "created_at"]
    )

    op.create_table(
        "assignments",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(40), nullable=False),
        sa.Column("user_id", sa.BigInteger, sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "request_id", sa.BigInteger, sa.ForeignKey("recruitment_requests.id"), nullable=False
        ),
        sa.Column("application_id", sa.BigInteger),
        sa.Column("role_in_request", sa.String(30), nullable=False),
        ts("starts_at", nullable=False, server_default=NOW),
        ts("ends_at"),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        ts("created_at", nullable=False, server_default=NOW),
        ts("updated_at", nullable=False, server_default=NOW),
        sa.UniqueConstraint("public_id", name="uq_assignments_public_id"),
        sa.CheckConstraint("ends_at IS NULL OR ends_at > starts_at", name="ck_assignments_period"),
        sa.CheckConstraint(
            "role_in_request IN ('recruiter','internal_evaluator','assessor')",
            name="ck_assignments_role",
        ),
    )
    op.create_index("ix_assignments_request_id", "assignments", ["request_id"])
    op.create_index("ix_assignments_application_id", "assignments", ["application_id"])
    op.create_index(
        "ix_assignments_user_request_ends", "assignments", ["user_id", "request_id", "ends_at"]
    )

    op.create_table(
        "status_history",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("entity_type", sa.String(30), nullable=False),
        sa.Column("entity_id", sa.BigInteger, nullable=False),
        sa.Column("from_status", sa.String(30)),
        sa.Column("to_status", sa.String(30), nullable=False),
        sa.Column("actor_id", sa.BigInteger, sa.ForeignKey("users.id")),
        sa.Column("reason", sa.Text),
        ts("at", nullable=False, server_default=NOW),
    )
    op.create_index(
        "ix_status_history_entity", "status_history", ["entity_type", "entity_id", "at"]
    )

    op.create_table(
        "email_log",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("purpose", sa.String(40), nullable=False),
        sa.Column("recipient", sa.String(254), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("error", sa.String(300)),
        sa.Column("missing_hash", sa.String(64)),
        sa.Column("attempt", sa.Integer, nullable=False, server_default="1"),
        sa.Column("subject_user_id", sa.BigInteger, sa.ForeignKey("users.id")),
        sa.Column("object_ref", sa.String(40)),
        ts("created_at", nullable=False, server_default=NOW),
        sa.CheckConstraint("status IN ('sent','failed')", name="ck_email_log_status"),
    )
    op.create_index(
        "ix_email_log_dedupe", "email_log", ["purpose", "subject_user_id", "object_ref"]
    )


def downgrade() -> None:
    for t in (
        "email_log",
        "status_history",
        "assignments",
        "request_comments",
        "request_versions",
        "request_skills",
        "request_positions",
        "recruitment_requests",
    ):
        op.drop_table(t)
