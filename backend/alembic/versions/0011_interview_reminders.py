"""automatic candidate reminders

Revision ID: 0011
Revises: 0010
"""

import sqlalchemy as sa

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "interview_reminders",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(40), nullable=False),
        sa.Column("interview_id", sa.BigInteger, sa.ForeignKey("interviews.id"), nullable=False),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("interview_link_version", sa.Integer, nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        sa.Column("cancel_reason", sa.String(60)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("public_id", name="uq_interview_reminders_public_id"),
        sa.CheckConstraint(
            "status IN ('scheduled','sending','sent','failed','unknown','cancelled')",
            name="ck_interview_reminders_status",
        ),
    )
    op.create_index("ix_interview_reminders_interview_id", "interview_reminders", ["interview_id"])
    op.create_index(
        "ix_interview_reminders_status_due", "interview_reminders", ["status", "due_at"]
    )
    op.create_index(
        "uq_interview_reminders_live",
        "interview_reminders",
        ["interview_id", "kind"],
        unique=True,
        postgresql_where=sa.text("status IN ('scheduled','sending')"),
    )
    # Interviews already invited or confirmed get their reminder (24 h before, if still ahead).
    op.execute(
        """
        INSERT INTO interview_reminders
            (public_id, interview_id, kind, due_at, interview_link_version, status)
        SELECT 'rem_' || lower(md5(random()::text || i.id)), i.id, 'candidate_24h',
               i.starts_at - interval '24 hours', i.link_version, 'scheduled'
        FROM interviews i
        WHERE i.status IN ('invited','confirmed') AND i.starts_at - interval '24 hours' > now()
        """
    )


def downgrade() -> None:
    op.drop_index("uq_interview_reminders_live", table_name="interview_reminders")
    op.drop_index("ix_interview_reminders_status_due", table_name="interview_reminders")
    op.drop_index("ix_interview_reminders_interview_id", table_name="interview_reminders")
    op.drop_table("interview_reminders")
