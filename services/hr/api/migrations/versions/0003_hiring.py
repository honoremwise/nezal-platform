"""Hiring: job openings, applicants (with their CV) and the hiring team's notes.

The public careers page finds a business by its short name through a function that only
returns the id (row-level security stays on for everything else).

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"
NEW = ("jobs", "applicants", "applicant_notes")


def org(table: str) -> list:
    return [
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name=f"fk_{table}_org_id_businesses", ondelete="CASCADE"),
    ]


def upgrade() -> None:
    op.create_table(
        "jobs",
        sa.Column("id", sa.Uuid(), nullable=False), *org("jobs"),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("department_id", sa.Uuid(), nullable=True),
        sa.Column("location", sa.String(120), nullable=True),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("description", sa.String(8000), nullable=False),
        sa.Column("openings", sa.Integer(), nullable=False),
        sa.Column("closes_on", sa.Date(), nullable=True),
        sa.Column("status", sa.String(6), nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_jobs"),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"], name="fk_jobs_department_id_departments",
                                ondelete="SET NULL"),
        sa.CheckConstraint("status IN ('draft', 'open', 'closed')", name="ck_jobs_status_known"),
        sa.CheckConstraint("kind IN ('permanent', 'fixed_term', 'casual', 'internship')", name="ck_jobs_kind_known"),
        sa.CheckConstraint("openings >= 1", name="ck_jobs_openings_positive"),
    )
    op.create_index("ix_jobs_status", "jobs", ["status"])
    op.create_table(
        "applicants",
        sa.Column("id", sa.Uuid(), nullable=False), *org("applicants"),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("first_name", sa.String(80), nullable=False),
        sa.Column("last_name", sa.String(80), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("phone", sa.String(32), nullable=True),
        sa.Column("message", sa.String(3000), nullable=True),
        sa.Column("source", sa.String(8), nullable=False),
        sa.Column("stage", sa.String(10), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("cv_filename", sa.String(160), nullable=True),
        sa.Column("cv_content_type", sa.String(100), nullable=True),
        sa.Column("cv_data", sa.LargeBinary(), nullable=True),
        sa.Column("employee_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_applicants"),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], name="fk_applicants_job_id_jobs", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name="fk_applicants_employee_id_employees",
                                ondelete="SET NULL"),
        sa.CheckConstraint("stage IN ('new', 'screening', 'interview', 'offer', 'hired', 'rejected')",
                           name="ck_applicants_stage_known"),
        sa.CheckConstraint("rating >= 0 AND rating <= 5", name="ck_applicants_rating_range"),
        sa.CheckConstraint("source IN ('careers', 'manual')", name="ck_applicants_source_known"),
    )
    op.create_index("ix_applicants_job_id", "applicants", ["job_id"])
    op.create_table(
        "applicant_notes",
        sa.Column("id", sa.Uuid(), nullable=False), *org("applicant_notes"),
        sa.Column("applicant_id", sa.Uuid(), nullable=False),
        sa.Column("text", sa.String(2000), nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_applicant_notes"),
        sa.ForeignKeyConstraint(["applicant_id"], ["applicants.id"], name="fk_applicant_notes_applicant_id_applicants",
                                ondelete="CASCADE"),
    )
    op.create_index("ix_applicant_notes_applicant_id", "applicant_notes", ["applicant_id"])
    for table in NEW:
        op.create_index(f"ix_{table}_org_id", table, ["org_id"])
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})"
        )
    # Only the id, only for a short name: nothing else about any business is readable this way.
    # The function runs as the table owner, which row-level security also restricts (FORCE), so
    # the owner may read businesses; hr_app (the app's role) still sees only its own business.
    op.execute(
        "DO $$ BEGIN EXECUTE format('CREATE POLICY owner_reads ON businesses FOR SELECT TO %I USING (true)', current_user); END $$"
    )
    op.execute(
        """
        CREATE FUNCTION business_id_for_slug(wanted text) RETURNS uuid
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public
        AS $$ SELECT id FROM businesses WHERE slug = wanted $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION business_id_for_slug(text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION business_id_for_slug(text) TO hr_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS business_id_for_slug(text)")
    op.execute("DROP POLICY IF EXISTS owner_reads ON businesses")
    for table in reversed(NEW):
        op.execute(f"DROP POLICY IF EXISTS business_own ON {table}")
        op.drop_table(table)
