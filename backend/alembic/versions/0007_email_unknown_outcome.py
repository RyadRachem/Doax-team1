"""email_log: status unknown for an SMTP outcome that could not be confirmed

Revision ID: 0007
Revises: 0006
"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_email_log_status", "email_log", type_="check")
    op.create_check_constraint(
        "ck_email_log_status", "email_log", "status IN ('sent','failed','unknown')"
    )


def downgrade() -> None:
    # Keep the rows: an unknown outcome is downgraded to failed (the safer reading for 0006).
    op.drop_constraint("ck_email_log_status", "email_log", type_="check")
    op.execute("UPDATE email_log SET status = 'failed' WHERE status = 'unknown'")
    op.create_check_constraint("ck_email_log_status", "email_log", "status IN ('sent','failed')")
