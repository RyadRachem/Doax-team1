"""candidates, applications, documents, CV profiles (CV import contract v1.0, docs/)

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

NOW = sa.text("now()")
PARTIAL_DATE = "'^[0-9]{4}(-(0[1-9]|1[0-2]))?$'"
DOC_TYPES = "('cv','cover_letter','diploma','transcript','certificate','portfolio','other')"
APP_STATUSES = "('received','screening','shortlisted','rejected','withdrawn','hired')"


def ts(name, **kw):
    return sa.Column(name, sa.DateTime(timezone=True), **kw)


def pk():
    return sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True)


def public_id(table):
    return (
        sa.Column("public_id", sa.String(40), nullable=False),
        sa.UniqueConstraint("public_id", name=f"uq_{table}_public_id"),
    )


def profile_fk():
    return sa.Column(
        "profile_id",
        sa.BigInteger,
        sa.ForeignKey("cv_profiles.id", ondelete="CASCADE"),
        nullable=False,
    )


def upgrade() -> None:
    op.create_table(
        "candidates",
        pk(),
        *public_id("candidates"),
        sa.Column("full_name", sa.String(200)),
        sa.Column("email", sa.String(254)),
        sa.Column("phone", sa.String(40)),
        sa.Column("city", sa.String(120)),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        ts("created_at", nullable=False, server_default=NOW),
        ts("updated_at", nullable=False, server_default=NOW),
    )
    op.create_index("ix_candidates_email", "candidates", ["email"])

    op.create_table(
        "applications",
        pk(),
        *public_id("applications"),
        sa.Column("candidate_id", sa.BigInteger, sa.ForeignKey("candidates.id"), nullable=False),
        sa.Column("posting_id", sa.BigInteger, sa.ForeignKey("job_postings.id"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        ts("created_at", nullable=False, server_default=NOW),
        ts("updated_at", nullable=False, server_default=NOW),
        sa.CheckConstraint(f"status IN {APP_STATUSES}", name="ck_applications_status"),
        sa.UniqueConstraint("candidate_id", "posting_id", name="uq_applications_candidate_posting"),
    )
    op.create_index("ix_applications_candidate_id", "applications", ["candidate_id"])
    op.create_index("ix_applications_posting_id", "applications", ["posting_id"])

    op.create_table(
        "candidate_documents",
        pk(),
        *public_id("candidate_documents"),
        sa.Column(
            "application_id", sa.BigInteger, sa.ForeignKey("applications.id"), nullable=False
        ),
        sa.Column("doc_type", sa.String(20), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("original_filename", sa.String(255)),
        sa.Column("content_type", sa.String(100)),
        sa.Column("size_bytes", sa.BigInteger),
        sa.Column("storage_key", sa.String(500)),
        ts("uploaded_at", nullable=False, server_default=NOW),
        sa.CheckConstraint(f"doc_type IN {DOC_TYPES}", name="ck_candidate_documents_doc_type"),
        sa.CheckConstraint("sha256 ~ '^[a-f0-9]{64}$'", name="ck_candidate_documents_sha256"),
        sa.CheckConstraint("size_bytes >= 0", name="ck_candidate_documents_size_bytes"),
    )
    op.create_index(
        "ix_candidate_documents_application_id", "candidate_documents", ["application_id"]
    )
    op.create_index("ix_candidate_documents_sha256", "candidate_documents", ["sha256"])

    op.create_table(
        "cv_profiles",
        pk(),
        *public_id("cv_profiles"),
        sa.Column(
            "application_id", sa.BigInteger, sa.ForeignKey("applications.id"), nullable=False
        ),
        sa.Column(
            "document_id", sa.BigInteger, sa.ForeignKey("candidate_documents.id"), nullable=False
        ),
        sa.Column("schema_version", sa.String(10), nullable=False),
        sa.Column("document_sha256", sa.String(64), nullable=False),
        sa.Column("document_language", sa.String(20), nullable=False),
        sa.Column("contact", sa.JSON),
        sa.Column("skills", sa.JSON, nullable=False),
        sa.Column("technologies", sa.JSON, nullable=False),
        sa.Column("certifications", sa.JSON, nullable=False),
        sa.Column("languages", sa.JSON, nullable=False),
        sa.Column("quality_flags", sa.JSON, nullable=False),
        sa.Column("estimated_experience_months", sa.Integer),
        sa.Column("stated_seniority", sa.String(100)),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("imported_by", sa.BigInteger, sa.ForeignKey("users.id")),
        ts("imported_at", nullable=False, server_default=NOW),
        sa.UniqueConstraint(
            "application_id", "document_id", name="uq_cv_profiles_application_document"
        ),
        sa.CheckConstraint("schema_version = '1.0'", name="ck_cv_profiles_schema_version"),
        sa.CheckConstraint(
            "document_sha256 ~ '^[a-f0-9]{64}$'", name="ck_cv_profiles_document_sha256"
        ),
        sa.CheckConstraint(
            "estimated_experience_months IS NULL OR estimated_experience_months >= 0",
            name="ck_cv_profiles_experience_months",
        ),
    )
    op.create_index("ix_cv_profiles_application_id", "cv_profiles", ["application_id"])
    op.create_index("ix_cv_profiles_document_id", "cv_profiles", ["document_id"])

    op.create_table(
        "cv_education",
        pk(),
        profile_fk(),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("qualification", sa.String(300), nullable=False),
        sa.Column("institution", sa.String(300)),
        sa.Column("graduation_year", sa.Integer),
        sa.CheckConstraint(
            "graduation_year IS NULL OR graduation_year BETWEEN 1000 AND 9999",
            name="ck_cv_education_graduation_year",
        ),
    )
    op.create_index("ix_cv_education_profile_id", "cv_education", ["profile_id"])

    op.create_table(
        "cv_experiences",
        pk(),
        profile_fk(),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("organization", sa.String(300)),
        sa.Column("start_date", sa.String(7)),
        sa.Column("end_date", sa.String(7)),
        sa.Column("responsibilities", sa.JSON, nullable=False),
        sa.Column("technologies", sa.JSON, nullable=False),
        sa.CheckConstraint(
            "kind IN ('employment','internship','freelance','unknown')",
            name="ck_cv_experiences_kind",
        ),
        sa.CheckConstraint(
            f"start_date IS NULL OR start_date ~ {PARTIAL_DATE}",
            name="ck_cv_experiences_start_date",
        ),
        sa.CheckConstraint(
            f"end_date IS NULL OR end_date = 'present' OR end_date ~ {PARTIAL_DATE}",
            name="ck_cv_experiences_end_date",
        ),
    )
    op.create_index("ix_cv_experiences_profile_id", "cv_experiences", ["profile_id"])

    op.create_table(
        "cv_projects",
        pk(),
        profile_fk(),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("name", sa.String(300), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("technologies", sa.JSON, nullable=False),
        sa.CheckConstraint(
            "kind IN ('professional','academic','personal','unknown')",
            name="ck_cv_projects_kind",
        ),
    )
    op.create_index("ix_cv_projects_profile_id", "cv_projects", ["profile_id"])

    op.create_table(
        "cv_skill_evidence",
        pk(),
        profile_fk(),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("skill", sa.String(200), nullable=False),
        sa.Column("evidence_type", sa.String(30), nullable=False),
        sa.Column("page", sa.Integer, nullable=False),
        sa.Column("chunk_id", sa.String(100), nullable=False),
        sa.Column("quotation", sa.Text, nullable=False),
        sa.Column("confidence", sa.Float),
        sa.Column("duration_months", sa.Integer),
        sa.CheckConstraint(
            "evidence_type IN "
            "('professional_project','academic_project','training_only','mentioned_only')",
            name="ck_cv_skill_evidence_evidence_type",
        ),
        sa.CheckConstraint("page >= 1", name="ck_cv_skill_evidence_page"),
        sa.CheckConstraint(
            "confidence IS NULL OR confidence BETWEEN 0 AND 1",
            name="ck_cv_skill_evidence_confidence",
        ),
        sa.CheckConstraint(
            "duration_months IS NULL OR duration_months >= 0",
            name="ck_cv_skill_evidence_duration_months",
        ),
    )
    op.create_index("ix_cv_skill_evidence_profile_id", "cv_skill_evidence", ["profile_id"])
    op.create_index("ix_cv_skill_evidence_skill", "cv_skill_evidence", ["skill"])


def downgrade() -> None:
    for t in (
        "cv_skill_evidence",
        "cv_projects",
        "cv_experiences",
        "cv_education",
        "cv_profiles",
        "candidate_documents",
        "applications",
        "candidates",
    ):
        op.drop_table(t)
