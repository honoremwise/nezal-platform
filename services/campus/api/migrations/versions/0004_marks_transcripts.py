"""Marks: who teaches what, mark sheets and marks; transcripts that can be checked online.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-29
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
TENANT = ("teaching", "mark_sheets", "marks", "transcripts")
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def _org(table: str) -> list:
    return [sa.Column("org_id", sa.Uuid(), nullable=False),
            sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name=f"fk_{table}_org_id_businesses", ondelete="CASCADE")]


def _id(table: str) -> list:
    return [sa.Column("id", sa.Uuid(), nullable=False), sa.PrimaryKeyConstraint("id", name=f"pk_{table}")]


def _fk(table: str, column: str, target: str, ondelete: str):
    return sa.ForeignKeyConstraint([column], [f"{target}.id"], name=f"fk_{table}_{column}_{target}", ondelete=ondelete)


def upgrade() -> None:
    op.create_table(
        "teaching", *_id("teaching"), *_org("teaching"),
        sa.Column("period_id", sa.Uuid(), nullable=False),
        sa.Column("module_id", sa.Uuid(), nullable=False),
        sa.Column("lecturer_email", sa.String(254), nullable=False),
        sa.Column("lecturer_name", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        _fk("teaching", "period_id", "periods", "RESTRICT"),
        _fk("teaching", "module_id", "modules", "RESTRICT"),
        sa.UniqueConstraint("period_id", "module_id", "lecturer_email", name="uq_teaching_period_module_lecturer"),
    )
    op.create_table(
        "mark_sheets", *_id("mark_sheets"), *_org("mark_sheets"),
        sa.Column("period_id", sa.Uuid(), nullable=False),
        sa.Column("module_id", sa.Uuid(), nullable=False),
        sa.Column("parts", JSONB(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("submitted_by", sa.String(120), nullable=True),
        sa.Column("submitted_at", TZ, nullable=True),
        sa.Column("approved_by", sa.String(120), nullable=True),
        sa.Column("approved_at", TZ, nullable=True),
        sa.Column("published_by", sa.String(120), nullable=True),
        sa.Column("published_at", TZ, nullable=True),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        _fk("mark_sheets", "period_id", "periods", "RESTRICT"),
        _fk("mark_sheets", "module_id", "modules", "RESTRICT"),
        sa.UniqueConstraint("period_id", "module_id", name="uq_mark_sheets_period_module"),
        sa.CheckConstraint("status IN ('draft', 'submitted', 'approved', 'published')", name="ck_mark_sheets_status_known"),
    )
    op.create_table(
        "marks", *_id("marks"), *_org("marks"),
        sa.Column("sheet_id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("parts", JSONB(), nullable=False),
        sa.Column("absent", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("total", sa.Numeric(5, 1), nullable=True),
        sa.Column("grade", sa.String(8), nullable=True),
        sa.Column("points", sa.Numeric(4, 2), nullable=True),
        sa.Column("passed", sa.Boolean(), nullable=True),
        sa.Column("updated_by", sa.String(120), nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        _fk("marks", "sheet_id", "mark_sheets", "CASCADE"),
        _fk("marks", "student_id", "students", "CASCADE"),
        sa.UniqueConstraint("sheet_id", "student_id", name="uq_marks_sheet_student"),
    )
    op.create_table(
        "transcripts", *_id("transcripts"), *_org("transcripts"),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(16), nullable=False),
        sa.Column("data", JSONB(), nullable=False),
        sa.Column("revoked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("issued_by", sa.String(120), nullable=False),
        sa.Column("issued_at", TZ, nullable=False),
        _fk("transcripts", "student_id", "students", "CASCADE"),
        sa.UniqueConstraint("code", name="uq_transcripts_code"),
    )
    for table in TENANT:
        op.create_index(f"ix_{table}_org_id", table, ["org_id"])
    for table, column in (("teaching", "period_id"), ("teaching", "module_id"), ("teaching", "lecturer_email"),
                          ("mark_sheets", "period_id"), ("mark_sheets", "module_id"), ("mark_sheets", "status"),
                          ("marks", "sheet_id"), ("marks", "student_id"), ("transcripts", "student_id")):
        op.create_index(f"ix_{table}_{column}", table, [column])

    for table in TENANT:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {', '.join(TENANT)} TO campus_app")


def downgrade() -> None:
    for table in ("transcripts", "marks", "mark_sheets", "teaching"):
        op.drop_table(table)
