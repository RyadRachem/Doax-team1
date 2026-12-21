"""audit_logs: actor role, AI-assisted indicator, operation key

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ADD COLUMN does not fire the append-only UPDATE trigger; existing rows get the defaults.
    op.add_column("audit_logs", sa.Column("actor_role", sa.String(30)))
    op.add_column(
        "audit_logs",
        sa.Column("ai_assisted", sa.Boolean, nullable=False, server_default=sa.false()),
    )
    op.add_column("audit_logs", sa.Column("operation_key", sa.String(100)))


def downgrade() -> None:
    op.drop_column("audit_logs", "operation_key")
    op.drop_column("audit_logs", "ai_assisted")
    op.drop_column("audit_logs", "actor_role")
