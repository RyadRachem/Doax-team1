"""recruitment requests: department, required experience and additional information (all optional)

Revision ID: 0015
Revises: 0014
"""

import sqlalchemy as sa

from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("recruitment_requests", sa.Column("department", sa.String(200), nullable=True))
    op.add_column("recruitment_requests", sa.Column("experience", sa.Text(), nullable=True))
    op.add_column("recruitment_requests", sa.Column("additional_info", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("recruitment_requests", "additional_info")
    op.drop_column("recruitment_requests", "experience")
    op.drop_column("recruitment_requests", "department")
