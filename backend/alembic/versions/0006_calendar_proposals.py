"""assessor calendar and interview proposals: invited status, assessor response,
unavailabilities, in-app notifications, interview preparation text

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

NOW = sa.text("now()")
STATUSES_OLD = "('proposed','confirmed','held','evaluated','to_reschedule','cancelled')"
STATUSES = "('proposed','invited','confirmed','held','evaluated','to_reschedule','cancelled')"


def upgrade() -> None:
    # Interviews already planned were sent to the candidate: in the new flow that is "invited".
    op.drop_constraint("ck_interviews_status", "interviews", type_="check")
    op.execute("UPDATE interviews SET status = 'invited' WHERE status = 'proposed'")
    op.create_check_constraint("ck_interviews_status", "interviews", f"status IN {STATUSES}")
    op.add_column("interviews", sa.Column("preparation", sa.Text))

    # Existing assignments were made directly by the evaluator: they count as accepted.
    op.add_column(
        "interview_assignments",
        sa.Column("response", sa.String(10), nullable=False, server_default="accepted"),
    )
    op.alter_column("interview_assignments", "response", server_default="pending")
    op.add_column("interview_assignments", sa.Column("responded_at", sa.DateTime(timezone=True)))
    op.create_check_constraint(
        "ck_interview_assignments_response",
        "interview_assignments",
        "response IN ('pending','accepted','declined')",
    )

    op.create_table(
        "unavailabilities",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(40), nullable=False),
        sa.Column(
            "user_id",
            sa.BigInteger,
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.String(300)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.UniqueConstraint("public_id", name="uq_unavailabilities_public_id"),
        sa.CheckConstraint("ends_at > starts_at", name="ck_unavailabilities_period"),
    )
    op.create_index(
        "ix_unavailabilities_user_period", "unavailabilities", ["user_id", "starts_at", "ends_at"]
    )

    op.create_table(
        "notifications",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(40), nullable=False),
        sa.Column(
            "user_id",
            sa.BigInteger,
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("entity_type", sa.String(30), nullable=False),
        sa.Column("entity_ref", sa.String(40), nullable=False),
        sa.Column("message", sa.String(500), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.UniqueConstraint("public_id", name="uq_notifications_public_id"),
    )
    op.create_index("ix_notifications_user_created", "notifications", ["user_id", "created_at"])

    # Assessors reach interviews through a request assignment (R8): give one to every assessor
    # already active on an interview of the request.
    op.execute(
        """
        INSERT INTO assignments (public_id, user_id, request_id, role_in_request, starts_at)
        SELECT DISTINCT ON (ia.assessor_id, jp.request_id)
               'asg_' || lower(md5(random()::text || ia.assessor_id || '-' || jp.request_id)),
               ia.assessor_id, jp.request_id, 'assessor', now()
        FROM interview_assignments ia
        JOIN interviews i ON i.id = ia.interview_id
        JOIN applications a ON a.id = i.application_id
        JOIN job_postings jp ON jp.id = a.posting_id
        WHERE ia.status = 'active'
          AND NOT EXISTS (
              SELECT 1 FROM assignments x
              WHERE x.user_id = ia.assessor_id AND x.request_id = jp.request_id
                AND x.role_in_request = 'assessor'
                AND (x.ends_at IS NULL OR x.ends_at > now())
          )
        """
    )


def downgrade() -> None:
    op.drop_index("ix_notifications_user_created", table_name="notifications")
    op.drop_table("notifications")
    op.drop_index("ix_unavailabilities_user_period", table_name="unavailabilities")
    op.drop_table("unavailabilities")
    op.drop_constraint("ck_interview_assignments_response", "interview_assignments", type_="check")
    op.drop_column("interview_assignments", "responded_at")
    op.drop_column("interview_assignments", "response")
    op.drop_column("interviews", "preparation")
    op.drop_constraint("ck_interviews_status", "interviews", type_="check")
    op.execute("UPDATE interviews SET status = 'proposed' WHERE status = 'invited'")
    op.create_check_constraint("ck_interviews_status", "interviews", f"status IN {STATUSES_OLD}")
