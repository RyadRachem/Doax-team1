"""request comments: the request version (submission number) each message refers to

Revision ID: 0014
Revises: 0013
"""

import sqlalchemy as sa

from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Nullable: messages written before this migration keep no version (shown as "version inconnue").
    op.add_column("request_comments", sa.Column("submission_no", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("request_comments", "submission_no")
