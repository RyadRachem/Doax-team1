"""job postings, search strategies, evaluation grids

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

NOW = sa.text("now()")
REVIEW = "status IN ('draft','submitted','approved','returned')"


def ts(name, **kw):
    return sa.Column(name, sa.DateTime(timezone=True), **kw)


def pk():
    return sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True)


def upgrade() -> None:
    op.create_table(
        "job_postings",
        pk(),
        sa.Column("public_id", sa.String(40), nullable=False),
        sa.Column(
            "request_id", sa.BigInteger, sa.ForeignKey("recruitment_requests.id"), nullable=False
        ),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("title", sa.String(200)),
        sa.Column("responsibilities", sa.Text),
        sa.Column("work_location", sa.String(300)),
        sa.Column("qualifications", sa.Text),
        sa.Column("employment_terms", sa.Text),
        sa.Column("required_documents", sa.JSON, nullable=False),
        sa.Column("review_comment", sa.Text),
        sa.Column("submissions", sa.Integer, nullable=False, server_default="0"),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        ts("created_at", nullable=False, server_default=NOW),
        ts("updated_at", nullable=False, server_default=NOW),
        sa.UniqueConstraint("public_id", name="uq_job_postings_public_id"),
        sa.UniqueConstraint("request_id", name="uq_job_postings_request_id"),
        sa.CheckConstraint(REVIEW, name="ck_job_postings_status"),
    )
    op.create_table(
        "job_posting_versions",
        pk(),
        sa.Column("posting_id", sa.BigInteger, sa.ForeignKey("job_postings.id"), nullable=False),
        sa.Column("version_no", sa.Integer, nullable=False),
        sa.Column("snapshot", sa.JSON, nullable=False),
        sa.Column("author_id", sa.BigInteger, sa.ForeignKey("users.id"), nullable=False),
        ts("created_at", nullable=False, server_default=NOW),
        sa.UniqueConstraint("posting_id", "version_no", name="uq_job_posting_versions_no"),
    )
    op.create_index("ix_job_posting_versions_posting_id", "job_posting_versions", ["posting_id"])
    op.create_table(
        "search_strategies",
        pk(),
        sa.Column("public_id", sa.String(40), nullable=False),
        sa.Column(
            "request_id", sa.BigInteger, sa.ForeignKey("recruitment_requests.id"), nullable=False
        ),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("channels", sa.JSON, nullable=False),
        sa.Column("review_comment", sa.Text),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        ts("created_at", nullable=False, server_default=NOW),
        ts("updated_at", nullable=False, server_default=NOW),
        sa.UniqueConstraint("public_id", name="uq_search_strategies_public_id"),
        sa.UniqueConstraint("request_id", name="uq_search_strategies_request_id"),
        sa.CheckConstraint(REVIEW, name="ck_search_strategies_status"),
    )
    op.create_table(
        "evaluation_grids",
        pk(),
        sa.Column("public_id", sa.String(40), nullable=False),
        sa.Column(
            "request_id", sa.BigInteger, sa.ForeignKey("recruitment_requests.id"), nullable=False
        ),
        sa.Column("version_no", sa.Integer, nullable=False),
        ts("locked_at"),
        sa.Column("change_reason", sa.Text),
        sa.Column("created_by", sa.BigInteger, sa.ForeignKey("users.id"), nullable=False),
        ts("created_at", nullable=False, server_default=NOW),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.UniqueConstraint("public_id", name="uq_evaluation_grids_public_id"),
        sa.UniqueConstraint("request_id", "version_no", name="uq_evaluation_grids_no"),
    )
    op.create_index("ix_evaluation_grids_request_id", "evaluation_grids", ["request_id"])
    op.create_table(
        "grid_criteria",
        pk(),
        sa.Column("public_id", sa.String(40), nullable=False),
        sa.Column(
            "grid_id",
            sa.BigInteger,
            sa.ForeignKey("evaluation_grids.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("skill_id", sa.BigInteger, sa.ForeignKey("request_skills.id")),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("label", sa.String(200), nullable=False),
        sa.Column("weight", sa.Integer, nullable=False),
        sa.Column("scale_max", sa.Integer, nullable=False),
        sa.Column("score_meanings", sa.JSON, nullable=False),
        sa.UniqueConstraint("public_id", name="uq_grid_criteria_public_id"),
        sa.CheckConstraint("weight > 0 AND weight <= 100", name="ck_grid_criteria_weight"),
        sa.CheckConstraint("scale_max BETWEEN 2 AND 20", name="ck_grid_criteria_scale_max"),
    )
    op.create_index("ix_grid_criteria_grid_id", "grid_criteria", ["grid_id"])


def downgrade() -> None:
    for t in (
        "grid_criteria",
        "evaluation_grids",
        "search_strategies",
        "job_posting_versions",
        "job_postings",
    ):
        op.drop_table(t)
