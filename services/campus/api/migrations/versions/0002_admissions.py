"""Admissions: intakes and their programmes, applications and their documents, emails to applicants.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-29
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
TENANT = ("intakes", "intake_programmes", "applications", "application_files", "email_log")
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def _org(table: str) -> list:
    return [sa.Column("org_id", sa.Uuid(), nullable=False),
            sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name=f"fk_{table}_org_id_businesses", ondelete="CASCADE")]


def _id(table: str) -> list:
    return [sa.Column("id", sa.Uuid(), nullable=False), sa.PrimaryKeyConstraint("id", name=f"pk_{table}")]


def upgrade() -> None:
    op.add_column("businesses", sa.Column("application_seq", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("businesses", sa.Column("timezone", sa.String(40), nullable=False, server_default="Africa/Kigali"))
    op.add_column("businesses", sa.Column("emails_enabled", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("businesses", sa.Column("admissions_email", sa.String(254), nullable=True))
    op.add_column("businesses", sa.Column("signatory_name", sa.String(120), nullable=True))
    op.add_column("businesses", sa.Column("signatory_title", sa.String(120), nullable=True))

    op.create_table(
        "intakes", *_id("intakes"), *_org("intakes"),
        sa.Column("name", sa.String(40), nullable=False),
        sa.Column("opens_on", sa.Date(), nullable=False),
        sa.Column("closes_on", sa.Date(), nullable=False),
        sa.Column("classes_start_on", sa.Date(), nullable=True),
        sa.Column("is_published", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("instructions", sa.Text(), nullable=True),
        sa.Column("letter_note", sa.Text(), nullable=True),
        sa.Column("requirements", JSONB(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        sa.UniqueConstraint("org_id", "name", name="uq_intakes_org_name"),
        sa.CheckConstraint("closes_on >= opens_on", name="ck_intakes_dates_order"),
    )
    op.create_table(
        "intake_programmes", *_id("intake_programmes"), *_org("intake_programmes"),
        sa.Column("intake_id", sa.Uuid(), nullable=False),
        sa.Column("programme_id", sa.Uuid(), nullable=False),
        sa.Column("places", sa.Integer(), nullable=True),
        sa.Column("created_at", TZ, nullable=False),
        sa.ForeignKeyConstraint(["intake_id"], ["intakes.id"], name="fk_intake_programmes_intake_id_intakes", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["programme_id"], ["programmes.id"], name="fk_intake_programmes_programme_id_programmes",
                                ondelete="RESTRICT"),
        sa.UniqueConstraint("intake_id", "programme_id", name="uq_intake_programmes_intake_programme"),
        sa.CheckConstraint("places IS NULL OR places >= 0", name="ck_intake_programmes_places_positive"),
    )
    op.create_table(
        "applications", *_id("applications"), *_org("applications"),
        sa.Column("intake_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.String(20), nullable=False),
        sa.Column("token", sa.String(43), nullable=False),
        sa.Column("first_name", sa.String(80), nullable=False),
        sa.Column("last_name", sa.String(80), nullable=False),
        sa.Column("other_names", sa.String(80), nullable=True),
        sa.Column("gender", sa.String(10), nullable=True),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("national_id", sa.String(40), nullable=True),
        sa.Column("nationality", sa.String(60), nullable=True),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("phone", sa.String(32), nullable=True),
        sa.Column("address", sa.String(300), nullable=True),
        sa.Column("guardian_name", sa.String(120), nullable=True),
        sa.Column("guardian_phone", sa.String(32), nullable=True),
        sa.Column("previous_school", sa.String(160), nullable=True),
        sa.Column("qualification", sa.String(160), nullable=True),
        sa.Column("results", sa.Text(), nullable=True),
        sa.Column("sponsor", sa.String(12), nullable=False),
        sa.Column("locale", sa.String(5), nullable=False),
        sa.Column("first_choice_id", sa.Uuid(), nullable=False),
        sa.Column("second_choice_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("admitted_programme_id", sa.Uuid(), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("staff_note", sa.Text(), nullable=True),
        sa.Column("decided_by", sa.String(120), nullable=True),
        sa.Column("decided_at", TZ, nullable=True),
        sa.Column("responded_at", TZ, nullable=True),
        sa.Column("student_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        sa.ForeignKeyConstraint(["intake_id"], ["intakes.id"], name="fk_applications_intake_id_intakes", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["first_choice_id"], ["programmes.id"], name="fk_applications_first_choice_id_programmes",
                                ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["second_choice_id"], ["programmes.id"], name="fk_applications_second_choice_id_programmes",
                                ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["admitted_programme_id"], ["programmes.id"],
                                name="fk_applications_admitted_programme_id_programmes", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], name="fk_applications_student_id_students", ondelete="SET NULL"),
        sa.UniqueConstraint("org_id", "number", name="uq_applications_org_number"),
        sa.UniqueConstraint("token", name="uq_applications_token"),
        sa.CheckConstraint(
            "status IN ('submitted', 'review', 'admitted', 'waitlisted', 'rejected', 'accepted', 'declined', 'enrolled', "
            "'withdrawn')", name="ck_applications_status_known"),
    )
    op.create_table(
        "application_files", *_id("application_files"), *_org("application_files"),
        sa.Column("application_id", sa.Uuid(), nullable=True),
        sa.Column("requirement", sa.String(40), nullable=True),
        sa.Column("claim", sa.String(43), nullable=False),
        sa.Column("filename", sa.String(200), nullable=False),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.ForeignKeyConstraint(["application_id"], ["applications.id"], name="fk_application_files_application_id_applications",
                                ondelete="CASCADE"),
    )
    op.create_table(
        "email_log", *_id("email_log"), *_org("email_log"),
        sa.Column("key", sa.String(160), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("to", sa.String(254), nullable=False),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.UniqueConstraint("org_id", "key", name="uq_email_log_org_key"),
    )
    for table in TENANT:
        op.create_index(f"ix_{table}_org_id", table, ["org_id"])
    for table, column in (("intake_programmes", "intake_id"), ("intake_programmes", "programme_id"),
                          ("applications", "intake_id"), ("applications", "email"), ("applications", "first_choice_id"),
                          ("applications", "status"), ("application_files", "application_id")):
        op.create_index(f"ix_{table}_{column}", table, [column])

    for table in TENANT:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {', '.join(TENANT)} TO campus_app")


def downgrade() -> None:
    for table in ("email_log", "application_files", "applications", "intake_programmes", "intakes"):
        op.drop_table(table)
    for column in ("signatory_title", "signatory_name", "admissions_email", "emails_enabled", "timezone", "application_seq"):
        op.drop_column("businesses", column)
