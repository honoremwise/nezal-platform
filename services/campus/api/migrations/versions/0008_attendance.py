"""Attendance: lecturers' registers per class, and the university's minimum attendance to sit an exam.

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-29
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
TENANT = ("attendance_sessions", "attendance_marks")
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def _fk(table: str, column: str, target: str):
    return sa.ForeignKeyConstraint([column], [f"{target}.id"], name=f"fk_{table}_{column}_{target}", ondelete="CASCADE")


def upgrade() -> None:
    op.add_column("businesses", sa.Column("min_attendance", sa.Integer(), nullable=True))
    op.create_table(
        "attendance_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("period_id", sa.Uuid(), nullable=False),
        sa.Column("module_id", sa.Uuid(), nullable=False),
        sa.Column("held_on", sa.Date(), nullable=False),
        sa.Column("topic", sa.String(200), nullable=True),
        sa.Column("taken_by", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_attendance_sessions"),
        _fk("attendance_sessions", "org_id", "businesses"),
        _fk("attendance_sessions", "period_id", "periods"),
        _fk("attendance_sessions", "module_id", "modules"),
    )
    op.create_table(
        "attendance_marks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(8), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_attendance_marks"),
        _fk("attendance_marks", "org_id", "businesses"),
        _fk("attendance_marks", "session_id", "attendance_sessions"),
        _fk("attendance_marks", "student_id", "students"),
        sa.UniqueConstraint("session_id", "student_id", name="uq_attendance_marks_session_student"),
        sa.CheckConstraint("status IN ('present', 'late', 'absent', 'excused')", name="ck_attendance_marks_status_known"),
    )
    for table, column in (("attendance_sessions", "org_id"), ("attendance_sessions", "period_id"),
                          ("attendance_sessions", "module_id"), ("attendance_marks", "org_id"),
                          ("attendance_marks", "session_id"), ("attendance_marks", "student_id")):
        op.create_index(f"ix_{table}_{column}", table, [column])
    for table in TENANT:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {', '.join(TENANT)} TO campus_app")


def downgrade() -> None:
    op.drop_table("attendance_marks")
    op.drop_table("attendance_sessions")
    op.drop_column("businesses", "min_attendance")
