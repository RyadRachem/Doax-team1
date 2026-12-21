"""stages 5-9: application intake and screening, manager opinions, synthesis, final decision,
complementary evaluations, request closure

Revision ID: 0013
Revises: 0012
"""

import sqlalchemy as sa

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def _updated_at() -> sa.Column:
    return sa.Column(
        "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    # ---- applications: intake (stage 5) and screening decision (stage 6) ----
    op.add_column(
        "applications",
        sa.Column("source", sa.String(20), nullable=False, server_default="recruiter"),
    )
    op.add_column("applications", sa.Column("channel", sa.String(120)))
    op.add_column("applications", sa.Column("cover_message", sa.Text))
    op.add_column("applications", sa.Column("consent_at", sa.DateTime(timezone=True)))
    op.add_column("applications", sa.Column("classification", sa.String(20)))
    op.add_column("applications", sa.Column("screening_note", sa.Text))
    op.add_column("applications", sa.Column("decision_reason", sa.Text))
    op.add_column(
        "applications",
        sa.Column(
            "decided_by",
            sa.BigInteger,
            sa.ForeignKey("users.id", name="fk_applications_decided_by_users"),
        ),
    )
    op.add_column("applications", sa.Column("decided_at", sa.DateTime(timezone=True)))
    op.create_check_constraint(
        "ck_applications_classification",
        "applications",
        "classification IS NULL OR classification IN ('priority','possible','unsuitable')",
    )
    op.create_check_constraint(
        "ck_applications_source", "applications", "source IN ('public_form','recruiter')"
    )

    # ---- requests: closure ----
    op.add_column("recruitment_requests", sa.Column("closure_kind", sa.String(12)))
    op.add_column("recruitment_requests", sa.Column("closed_reason", sa.Text))
    op.add_column("recruitment_requests", sa.Column("closed_at", sa.DateTime(timezone=True)))
    op.create_check_constraint(
        "ck_recruitment_requests_closure_kind",
        "recruitment_requests",
        "closure_kind IS NULL OR closure_kind IN ('completed','cancelled')",
    )

    # ---- manager opinions (stage 6) ----
    op.create_table(
        "manager_opinions",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(40), nullable=False),
        sa.Column(
            "application_id", sa.BigInteger, sa.ForeignKey("applications.id"), nullable=False
        ),
        sa.Column("manager_id", sa.BigInteger, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("requested_by", sa.BigInteger, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("question", sa.Text, nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="requested"),
        sa.Column("opinion", sa.String(20)),
        sa.Column("comment", sa.Text),
        sa.Column(
            "requested_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("given_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("public_id", name="uq_manager_opinions_public_id"),
        sa.CheckConstraint("status IN ('requested','given')", name="ck_manager_opinions_status"),
        sa.CheckConstraint(
            "opinion IS NULL OR opinion IN ('favorable','reserved','unfavorable')",
            name="ck_manager_opinions_opinion",
        ),
        sa.CheckConstraint(
            "status = 'requested' OR (opinion IS NOT NULL AND given_at IS NOT NULL)",
            name="ck_manager_opinions_given",
        ),
    )
    op.create_index("ix_manager_opinions_application_id", "manager_opinions", ["application_id"])
    op.create_index("ix_manager_opinions_manager_id", "manager_opinions", ["manager_id"])
    op.create_index(
        "uq_manager_opinions_open",
        "manager_opinions",
        ["application_id"],
        unique=True,
        postgresql_where=sa.text("status = 'requested'"),
    )

    # ---- synthesis (stage 8) ----
    op.create_table(
        "evaluation_syntheses",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(40), nullable=False),
        sa.Column(
            "request_id", sa.BigInteger, sa.ForeignKey("recruitment_requests.id"), nullable=False
        ),
        sa.Column("round", sa.Integer, nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="draft"),
        sa.Column("summary", sa.Text),
        sa.Column("recommendations", sa.JSON, nullable=False),
        sa.Column("author_id", sa.BigInteger, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("forwarded_by", sa.BigInteger, sa.ForeignKey("users.id")),
        sa.Column("forwarded_at", sa.DateTime(timezone=True)),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        _created_at(),
        _updated_at(),
        sa.UniqueConstraint("public_id", name="uq_evaluation_syntheses_public_id"),
        sa.UniqueConstraint("request_id", "round", name="uq_evaluation_syntheses_round"),
        sa.CheckConstraint(
            "status IN ('draft','forwarded')", name="ck_evaluation_syntheses_status"
        ),
    )
    op.create_index("ix_evaluation_syntheses_request_id", "evaluation_syntheses", ["request_id"])

    # ---- final decision (stage 9) ----
    op.create_table(
        "final_decisions",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(40), nullable=False),
        sa.Column(
            "request_id", sa.BigInteger, sa.ForeignKey("recruitment_requests.id"), nullable=False
        ),
        sa.Column("synthesis_id", sa.BigInteger, sa.ForeignKey("evaluation_syntheses.id")),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("application_ids", sa.JSON, nullable=False),
        sa.Column("justification", sa.Text, nullable=False),
        sa.Column("status", sa.String(12), nullable=False, server_default="pending"),
        sa.Column("proposed_by", sa.BigInteger, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("hr_validated_by", sa.BigInteger, sa.ForeignKey("users.id")),
        sa.Column("hr_validated_at", sa.DateTime(timezone=True)),
        sa.Column("manager_validated_by", sa.BigInteger, sa.ForeignKey("users.id")),
        sa.Column("manager_validated_at", sa.DateTime(timezone=True)),
        sa.Column("refused_by", sa.BigInteger, sa.ForeignKey("users.id")),
        sa.Column("refusal_reason", sa.Text),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        _created_at(),
        _updated_at(),
        sa.UniqueConstraint("public_id", name="uq_final_decisions_public_id"),
        sa.CheckConstraint("kind IN ('hire','hire_nobody')", name="ck_final_decisions_kind"),
        sa.CheckConstraint(
            "status IN ('pending','validated','refused','superseded')",
            name="ck_final_decisions_status",
        ),
        sa.CheckConstraint(
            "status <> 'validated' OR (hr_validated_at IS NOT NULL "
            "AND manager_validated_at IS NOT NULL)",
            name="ck_final_decisions_dual_validation",
        ),
    )
    op.create_index("ix_final_decisions_request_id", "final_decisions", ["request_id"])
    op.create_index(
        "uq_final_decisions_open",
        "final_decisions",
        ["request_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('pending','validated')"),
    )

    # ---- complementary evaluations (stage 9 -> 7) ----
    op.create_table(
        "complementary_evaluations",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(40), nullable=False),
        sa.Column(
            "request_id", sa.BigInteger, sa.ForeignKey("recruitment_requests.id"), nullable=False
        ),
        sa.Column(
            "application_id", sa.BigInteger, sa.ForeignKey("applications.id"), nullable=False
        ),
        sa.Column("requested_by", sa.BigInteger, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="open"),
        sa.Column("synthesis_id", sa.BigInteger, sa.ForeignKey("evaluation_syntheses.id")),
        sa.Column("returned_at", sa.DateTime(timezone=True)),
        _created_at(),
        sa.UniqueConstraint("public_id", name="uq_complementary_evaluations_public_id"),
        sa.CheckConstraint(
            "status IN ('open','returned')", name="ck_complementary_evaluations_status"
        ),
        sa.CheckConstraint(
            "status = 'open' OR (returned_at IS NOT NULL AND synthesis_id IS NOT NULL)",
            name="ck_complementary_evaluations_returned",
        ),
    )
    op.create_index(
        "ix_complementary_evaluations_request_id", "complementary_evaluations", ["request_id"]
    )
    op.create_index(
        "ix_complementary_evaluations_application_id",
        "complementary_evaluations",
        ["application_id"],
    )


def downgrade() -> None:
    op.drop_table("complementary_evaluations")
    op.drop_table("final_decisions")
    op.drop_table("evaluation_syntheses")
    op.drop_table("manager_opinions")
    op.drop_constraint(
        "ck_recruitment_requests_closure_kind", "recruitment_requests", type_="check"
    )
    for col in ("closed_at", "closed_reason", "closure_kind"):
        op.drop_column("recruitment_requests", col)
    op.drop_constraint("ck_applications_source", "applications", type_="check")
    op.drop_constraint("ck_applications_classification", "applications", type_="check")
    for col in (
        "decided_at",
        "decided_by",
        "decision_reason",
        "screening_note",
        "classification",
        "consent_at",
        "cover_message",
        "channel",
        "source",
    ):
        op.drop_column("applications", col)
