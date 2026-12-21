"""signed candidate links (interview link_version) and candidate reschedule requests

Revision ID: 0010
Revises: 0009
"""

import sqlalchemy as sa

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "interviews",
        sa.Column("link_version", sa.Integer, nullable=False, server_default="1"),
    )
    op.create_table(
        "reschedule_requests",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(40), nullable=False),
        sa.Column("interview_id", sa.BigInteger, sa.ForeignKey("interviews.id"), nullable=False),
        sa.Column("interview_link_version", sa.Integer, nullable=False),
        sa.Column("message", sa.Text, nullable=False),
        sa.Column("preferred_slots", sa.JSON, nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("resolution", sa.String(20)),
        sa.Column("resolution_note", sa.Text),
        sa.Column("resolved_by", sa.BigInteger, sa.ForeignKey("users.id")),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("public_id", name="uq_reschedule_requests_public_id"),
        sa.CheckConstraint("status IN ('open','resolved')", name="ck_reschedule_requests_status"),
        sa.CheckConstraint(
            "resolution IS NULL OR resolution IN ('rescheduled','kept','cancelled','other')",
            name="ck_reschedule_requests_resolution",
        ),
        sa.CheckConstraint(
            "status = 'open' OR (resolution IS NOT NULL AND resolved_at IS NOT NULL)",
            name="ck_reschedule_requests_resolved",
        ),
    )
    op.create_index(
        "ix_reschedule_requests_interview_status",
        "reschedule_requests",
        ["interview_id", "status"],
    )


def downgrade() -> None:
    op.drop_index("ix_reschedule_requests_interview_status", table_name="reschedule_requests")
    op.drop_table("reschedule_requests")
    op.drop_column("interviews", "link_version")
