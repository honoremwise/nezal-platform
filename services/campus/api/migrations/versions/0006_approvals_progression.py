"""Heads of department and deans approve; resits; moving up a year; graduations; transcript requests.

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-29
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
TENANT = ("progressions", "graduations", "transcript_requests")
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def _org(table: str) -> list:
    return [sa.Column("org_id", sa.Uuid(), nullable=False),
            sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name=f"fk_{table}_org_id_businesses", ondelete="CASCADE")]


def _id(table: str) -> list:
    return [sa.Column("id", sa.Uuid(), nullable=False), sa.PrimaryKeyConstraint("id", name=f"pk_{table}")]


def _fk(table: str, column: str, target: str, ondelete: str):
    return sa.ForeignKeyConstraint([column], [f"{target}.id"], name=f"fk_{table}_{column}_{target}", ondelete=ondelete)


def upgrade() -> None:
    op.add_column("schools", sa.Column("dean_email", sa.String(254), nullable=True))
    op.add_column("schools", sa.Column("dean_name", sa.String(120), nullable=True))
    op.add_column("departments", sa.Column("head_email", sa.String(254), nullable=True))
    op.add_column("departments", sa.Column("head_name", sa.String(120), nullable=True))
    op.add_column("businesses", sa.Column("registration_approval", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("businesses", sa.Column("resit_cap", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("businesses", sa.Column("progression_percent", sa.Integer(), nullable=False, server_default="100"))
    op.add_column("businesses", sa.Column("progression_min_gpa", sa.Numeric(4, 2), nullable=True))
    op.add_column("businesses", sa.Column("transcript_fee", sa.Numeric(14, 2), nullable=True))

    op.add_column("mark_sheets", sa.Column("kind", sa.String(8), nullable=False, server_default="normal"))
    op.add_column("mark_sheets", sa.Column("checked_by", sa.String(120), nullable=True))
    op.add_column("mark_sheets", sa.Column("checked_at", TZ, nullable=True))
    op.drop_constraint("uq_mark_sheets_period_module", "mark_sheets", type_="unique")
    op.create_unique_constraint("uq_mark_sheets_period_module_kind", "mark_sheets", ["period_id", "module_id", "kind"])
    op.drop_constraint("ck_mark_sheets_status_known", "mark_sheets", type_="check")
    op.create_check_constraint("ck_mark_sheets_status_known", "mark_sheets",
                               "status IN ('draft', 'submitted', 'checked', 'approved', 'published')")
    op.create_check_constraint("ck_mark_sheets_kind_known", "mark_sheets", "kind IN ('normal', 'resit')")
    op.drop_constraint("ck_registrations_status_known", "registrations", type_="check")
    op.create_check_constraint("ck_registrations_status_known", "registrations",
                               "status IN ('requested', 'registered', 'cancelled')")

    op.create_table(
        "progressions", *_id("progressions"), *_org("progressions"),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("year_id", sa.Uuid(), nullable=False),
        sa.Column("decision", sa.String(10), nullable=False),
        sa.Column("from_year", sa.Integer(), nullable=False),
        sa.Column("to_year", sa.Integer(), nullable=False),
        sa.Column("credits_attempted", sa.Integer(), nullable=False),
        sa.Column("credits_earned", sa.Integer(), nullable=False),
        sa.Column("gpa", sa.Numeric(4, 2), nullable=True),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        _fk("progressions", "student_id", "students", "CASCADE"),
        _fk("progressions", "year_id", "academic_years", "RESTRICT"),
        sa.UniqueConstraint("student_id", "year_id", name="uq_progressions_student_year"),
        sa.CheckConstraint("decision IN ('progress', 'repeat', 'complete')", name="ck_progressions_decision_known"),
    )
    op.create_table(
        "graduations", *_id("graduations"), *_org("graduations"),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("list_name", sa.String(80), nullable=False),
        sa.Column("graduated_on", sa.Date(), nullable=False),
        sa.Column("programme_id", sa.Uuid(), nullable=False),
        sa.Column("gpa", sa.Numeric(4, 2), nullable=True),
        sa.Column("award_class", sa.String(60), nullable=True),
        sa.Column("credits_earned", sa.Integer(), nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        _fk("graduations", "student_id", "students", "CASCADE"),
        _fk("graduations", "programme_id", "programmes", "RESTRICT"),
        sa.UniqueConstraint("student_id", name="uq_graduations_student"),
    )
    op.create_table(
        "transcript_requests", *_id("transcript_requests"), *_org("transcript_requests"),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.String(300), nullable=False),
        sa.Column("copies", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("fee", sa.Numeric(14, 2), nullable=True),
        sa.Column("transcript_id", sa.Uuid(), nullable=True),
        sa.Column("handled_by", sa.String(120), nullable=True),
        sa.Column("handled_at", TZ, nullable=True),
        sa.Column("created_at", TZ, nullable=False),
        _fk("transcript_requests", "student_id", "students", "CASCADE"),
        _fk("transcript_requests", "transcript_id", "transcripts", "SET NULL"),
        sa.CheckConstraint("status IN ('requested', 'issued', 'declined')", name="ck_transcript_requests_status_known"),
    )
    for table in TENANT:
        op.create_index(f"ix_{table}_org_id", table, ["org_id"])
    for table, column in (("progressions", "student_id"), ("progressions", "year_id"), ("graduations", "list_name"),
                          ("transcript_requests", "student_id"), ("transcript_requests", "status")):
        op.create_index(f"ix_{table}_{column}", table, [column])
    for table in TENANT:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {', '.join(TENANT)} TO campus_app")


def downgrade() -> None:
    for table in ("transcript_requests", "graduations", "progressions"):
        op.drop_table(table)
    op.execute("DELETE FROM registrations WHERE status = 'requested'")
    op.drop_constraint("ck_registrations_status_known", "registrations", type_="check")
    op.create_check_constraint("ck_registrations_status_known", "registrations", "status IN ('registered', 'cancelled')")
    op.execute("DELETE FROM mark_sheets WHERE kind = 'resit'")
    op.execute("UPDATE mark_sheets SET status = 'submitted' WHERE status = 'checked'")
    op.drop_constraint("ck_mark_sheets_kind_known", "mark_sheets", type_="check")
    op.drop_constraint("ck_mark_sheets_status_known", "mark_sheets", type_="check")
    op.create_check_constraint("ck_mark_sheets_status_known", "mark_sheets",
                               "status IN ('draft', 'submitted', 'approved', 'published')")
    op.drop_constraint("uq_mark_sheets_period_module_kind", "mark_sheets", type_="unique")
    op.create_unique_constraint("uq_mark_sheets_period_module", "mark_sheets", ["period_id", "module_id"])
    for column in ("checked_at", "checked_by", "kind"):
        op.drop_column("mark_sheets", column)
    for column in ("transcript_fee", "progression_min_gpa", "progression_percent", "resit_cap", "registration_approval"):
        op.drop_column("businesses", column)
    op.drop_column("departments", "head_name")
    op.drop_column("departments", "head_email")
    op.drop_column("schools", "dean_name")
    op.drop_column("schools", "dean_email")
