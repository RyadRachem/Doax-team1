"""approved candidate messages (human-approved drafts sent after commit)

Revision ID: 0012
Revises: 0011
"""

import sqlalchemy as sa

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "candidate_messages",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(40), nullable=False),
        sa.Column("operation_key", sa.String(100), nullable=False),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("candidate_id", sa.BigInteger, sa.ForeignKey("candidates.id"), nullable=False),
        sa.Column(
            "primary_interview_id", sa.BigInteger, sa.ForeignKey("interviews.id"), nullable=False
        ),
        sa.Column("interview_ids", sa.JSON, nullable=False),
        sa.Column("language", sa.String(2), nullable=False),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("approved_by", sa.BigInteger, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ai_assisted", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(300)),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("public_id", name="uq_candidate_messages_public_id"),
        sa.UniqueConstraint("operation_key", "candidate_id", name="uq_candidate_messages_op_cand"),
        sa.CheckConstraint(
            "kind IN ('replanning','clarification','availability_request')",
            name="ck_candidate_messages_kind",
        ),
        sa.CheckConstraint(
            "status IN ('queued','sent','failed','unknown')",
            name="ck_candidate_messages_status",
        ),
        sa.CheckConstraint("language IN ('fr','en')", name="ck_candidate_messages_language"),
    )
    op.create_index("ix_candidate_messages_operation_key", "candidate_messages", ["operation_key"])
    op.create_index(
        "ix_candidate_messages_primary_interview_id",
        "candidate_messages",
        ["primary_interview_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_candidate_messages_primary_interview_id", table_name="candidate_messages")
    op.drop_index("ix_candidate_messages_operation_key", table_name="candidate_messages")
    op.drop_table("candidate_messages")
